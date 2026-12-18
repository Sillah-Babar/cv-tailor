"""Loads the candidate profile: everything the CV agent knows about the candidate.

A profile is a folder of text files (.tex, .md, .txt, .yml/.yaml). The first .tex file
that contains \\documentclass is the LaTeX template used for rendering. LaTeX is turned
into plain readable text before it is shown to the agents.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

PROFILE_SUFFIXES = {".tex", ".md", ".txt", ".yml", ".yaml"}


@dataclass
class Profile:
  folder: Path
  files: list[str]
  text: str
  template_tex: str | None
  template_path: Path | None
  candidate_name: str | None = None


def _unwrap(pattern: str, text: str) -> str:
  prev = None
  while prev != text:
    prev, text = text, re.sub(pattern, r"\1", text)
  return text


def latex_to_text(tex: str) -> str:
  """Turns a resume.cls-style CV into plain text that a model can read easily."""
  code = re.sub(r"(?<!\\)%.*", "", tex)
  name = re.search(r"\\name\{([^}]*)\}", code)
  begin = code.find("\\begin{document}")
  body = code[begin + len("\\begin{document}"):] if begin != -1 else code
  body = body.split("\\end{document}")[0]

  body = re.sub(r"\\begin\{rSection\}\s*\{([^}]*)\}", lambda m: f"\n## {m.group(1).strip()}\n", body)
  body = re.sub(r"\\(begin|end)\s*\{(itemize|enumerate|rSection|center)\}", "\n", body)
  body = re.sub(r"\\itemsep\s*-?[\d.]+\s*pt", "", body)
  body = re.sub(r"\\[vh]space\*?\{[^}]*\}", "", body)
  body = re.sub(r"\\item(?![A-Za-z])", "\n- ", body)
  body = body.replace("\\hfill", " | ").replace("\\\\", "\n")
  body = _unwrap(r"\\(?:textbf|textit|emph|underline)\{([^{}]*)\}", body)
  body = _unwrap(r"\{\\(?:bf|it|em)\s+([^{}]*)\}", body)
  for escaped, plain in ((r"\&", "&"), (r"\%", "%"), (r"\$", "$"), (r"\#", "#"), (r"\_", "_"),
                         (r"\{", "\x00"), (r"\}", "\x01")):
    body = body.replace(escaped, plain)
  body = body.replace("{", "").replace("}", "").replace("\x00", "{").replace("\x01", "}")

  lines: list[str] = []
  for raw in body.splitlines():
    line = re.sub(r"\s+", " ", raw).strip()
    if not line:
      continue
    if line.startswith("## ") and lines:
      lines.append("")
    lines.append(line)
  if name:
    lines.insert(0, f"Name: {name.group(1).strip()}")
  return "\n".join(lines)


def candidate_name(tex: str) -> str | None:
  """The name in the template's \\name{...} command, if there is one."""
  match = re.search(r"\\name\{([^}]*)\}", re.sub(r"(?<!\\)%.*", "", tex))
  return (match.group(1).strip() or None) if match else None


def load_profile(folder) -> Profile:
  folder = Path(folder)
  if not folder.is_dir():
    raise FileNotFoundError(f"Profile folder not found: {folder}")
  paths = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in PROFILE_SUFFIXES)
  if not paths:
    raise ValueError(f"No profile files (.tex, .md, .txt, .yml) in {folder}")
  parts, template_tex, template_path = [], None, None
  for path in paths:
    content = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".tex":
      if template_tex is None and "\\documentclass" in content:
        template_tex, template_path = content, path
      content = latex_to_text(content)
    parts.append(f"=== {path.name} ===\n{content.strip()}")
  return Profile(folder=folder, files=[p.name for p in paths], text="\n\n".join(parts),
                 template_tex=template_tex, template_path=template_path,
                 candidate_name=candidate_name(template_tex) if template_tex else None)
