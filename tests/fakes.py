"""Test utility: a scripted stand-in for the LLM, so the whole workflow runs offline.

Each agent is recognised by the role line its real instruction starts with, and the CV agent
also by its mode (advisor or reviewer). Every request the code sends is recorded, so tests can
check what each agent was actually given.
"""

from __future__ import annotations

from typing import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

ROLE_KEYS = {
    "You are the JOB AGENT": "job",
    "You are the COVER LETTER AGENT": "letter",
}


def role_of(system_instruction: str) -> str:
  if "You are the CV AGENT" in system_instruction:
    return "cv_reviewer" if "MODE: REVIEWER" in system_instruction else "cv_advisor"
  for marker, key in ROLE_KEYS.items():
    if marker in system_instruction:
      return key
  raise AssertionError("request from an unknown agent:\n" + system_instruction[:300])


def call(name: str, **args):
  return ("call", name, args)


def say(text: str):
  return ("text", text)


class ScriptedLlm(BaseLlm):
  """Replies with the next scripted step for the agent that is asking."""

  script: dict = {}
  requests: list = []
  position: dict = {}

  def model_post_init(self, context) -> None:
    super().model_post_init(context)
    self.requests = []
    self.position = {}

  async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
    system = str(llm_request.config.system_instruction or "")
    role = role_of(system)
    self.requests.append((role, system, llm_request.contents))
    steps = self.script.get(role, [])
    i = self.position.get(role, 0)
    if i >= len(steps):
      raise AssertionError(f"script for {role} ran out after {i} steps")
    self.position[role] = i + 1
    kind, *rest = steps[i]
    if kind == "call":
      name, args = rest
      part = types.Part.from_function_call(name=name, args=args)
    else:
      part = types.Part.from_text(text=rest[0])
    yield LlmResponse(content=types.Content(role="model", parts=[part]))

  def tool_results(self, role: str) -> list[dict]:
    """All function responses the given agent received, each once, in order.

    Within one turn every request repeats the earlier contents, so only the last request of each
    turn is read. A request whose contents extend the previous request's contents is the same turn.
    """
    turns: list[list] = []
    previous = None
    for r, _, contents in self.requests:
      if r != role:
        continue
      contents = list(contents or [])
      if previous is not None and len(contents) > len(previous) and contents[:len(previous)] == previous:
        turns[-1] = contents
      else:
        turns.append(contents)
      previous = contents
    out = []
    for contents in turns:
      for content in contents:
        for part in content.parts or []:
          if part.function_response:
            out.append({"name": part.function_response.name, **(part.function_response.response or {})})
    return out
