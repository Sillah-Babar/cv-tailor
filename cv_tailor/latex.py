"""CV markdown -> LaTeX in the resume.cls style, and a LaTeX validity/safety checker.

The job agent writes the CV in a small markdown convention (see README). The renderer turns
it into the same LaTeX the candidate's Overleaf template uses: `rSection` blocks, bold role
lines with right-aligned dates, employer lines with italic locations, and tight itemize
lists. All text is escaped, so model output can never inject LaTeX commands. The preamble
and contact header are copied verbatim from the candidate's own template.
"""

from __future__ import annotations

import re


class TemplateError(ValueError):
  """The LaTeX template cannot be used for rendering."""


_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_ESCAPE_RE = re.compile(r"[\\&%$#_{}~^]")
_INLINE_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)|\*\*(.+?)\*\*|\*(.+?)\*")
_SPLIT_RIGHT = re.compile(r"\s+\|\s+")


def escape_latex(text: str) -> str:
  """Escapes every character that has a special meaning in LaTeX."""
  return _ESCAPE_RE.sub(lambda m: _ESCAPES[m.group()], text)


def _inline(text: str) -> str:
  """Escapes text and converts **bold**, *italic* and [links](url)."""
  out, pos = [], 0
  for m in _INLINE_RE.finditer(text):
    out.append(escape_latex(text[pos:m.start()]))
    if m.group(1) is not None:  # link: the template loads no hyperref, so keep it as text
      out.append(f"{escape_latex(m.group(1))} ({escape_latex(m.group(2))})")
    elif m.group(3) is not None:
      out.append(r"\textbf{" + _inline(m.group(3)) + "}")
    else:
      out.append(r"\textit{" + _inline(m.group(4)) + "}")
    pos = m.end()
  out.append(escape_latex(text[pos:]))
  return "".join(out)


def _split_right(text: str) -> tuple[str, str | None]:
  parts = _SPLIT_RIGHT.split(text.strip(), maxsplit=1)
  return (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else (parts[0].strip(), None)


def _guard(line: str) -> str:
  # After "\\" a line that starts with "[" would be parsed as \\[<length>].
  return "{}" + line if line.startswith("[") else line


def render_body(markdown: str) -> str:
  """Renders CV markdown into rSection blocks (no preamble)."""
  sections: list[list[str]] = []
  current: list[str] | None = None
  has_entry = False
  in_list = False

  def close_list():
    nonlocal in_list
    if in_list:
      current.append("\\end{itemize}")
      in_list = False

  for raw in markdown.splitlines():
    line = raw.strip()
    if not line:
      continue
    if line.startswith("# "):
      if current is not None:
        close_list()
        current.append("\\end{rSection}")
      current = ["\\begin{rSection}{" + _inline(line[2:].strip()) + "}"]
      sections.append(current)
      has_entry = False
      continue
    if current is None:
      raise ValueError(f"Text before the first '# SECTION' heading: {line[:60]!r}")

    if line.startswith("## "):
      close_list()
      if len(current) > 1:
        current.append("")
      left, right = _split_right(line[3:])
      current.append("\\textbf{" + _inline(left) + "}" + (f" \\hfill {_inline(right)}" if right else "") + "\\\\")
      has_entry = True
    elif line.startswith("### "):
      close_list()
      left, right = _split_right(line[4:])
      if " [" in left:
        name, tags = left.split(" [", 1)
        head = "\\textbf{" + _inline(name.strip()) + "} [" + _inline(tags)
      else:
        head = "\\textbf{" + _inline(left) + "}"
      current.append(head + (f" \\hfill \\textit{{{_inline(right)}}}" if right else ""))
      has_entry = True
    elif line.startswith(("- ", "* ")):
      item = "\\item " + _inline(line[2:].strip())
      if has_entry:
        if not in_list:
          current.extend(["\\begin{itemize}", "\\itemsep -3pt"])
          in_list = True
      current.append(item)
    else:
      close_list()
      left, right = _split_right(line)
      rendered = _inline(left) + (f" \\hfill {_inline(right)}" if right else "")
      current.append(_guard(rendered) + "\\\\")

  if current is not None:
    close_list()
    current.append("\\end{rSection}")
  if not sections:
    raise ValueError("The CV has no '# SECTION' headings.")
  return "\n\n".join("\n".join(s) for s in sections)


def _first_section_offset(template_tex: str) -> int:
  offset = 0
  for line in template_tex.splitlines(keepends=True):
    code = re.sub(r"(?<!\\)%.*", "", line)
    idx = code.find("\\begin{rSection}")
    if idx != -1:
      return offset + idx
    offset += len(line)
  return -1


def render_cv(markdown: str, template_tex: str) -> str:
  """Full document: the template's preamble and header, then the rendered sections."""
  idx = _first_section_offset(template_tex)
  if idx == -1:
    raise TemplateError("The LaTeX template has no \\begin{rSection} block to replace.")
  header = template_tex[:idx].rstrip()
  return header + "\n\n" + render_body(markdown) + "\n\n\\end{document}\n"


# --------------------------------------------------------------------------- checker --

_FORBIDDEN = ("input", "include", "write", "write18", "immediate", "openin", "openout", "read",
              "catcode", "directlua", "ShellEscape", "special", "usepackage{shellesc")
_FORBIDDEN_RE = re.compile(r"\\(input|include|write|immediate|openin|openout|read|catcode|directlua|ShellEscape|special)(?![A-Za-z])")
_ENV_RE = re.compile(r"\\(begin|end)\s*\{([^}]*)\}")
_TABULAR_ENVS = ("tabular", "tabularx", "tabular*", "array", "align", "align*", "longtable")


def _strip_comments(tex: str) -> str:
  return re.sub(r"(?<!\\)%.*", "", tex)


def _line_of(text: str, pos: int) -> int:
  return text.count("\n", 0, pos) + 1


def check_latex(tex: str) -> list[str]:
  """Returns a list of problems that would break the Overleaf build or are unsafe. Empty = OK."""
  code = _strip_comments(tex)
  issues: list[str] = []

  for m in _FORBIDDEN_RE.finditer(code):
    issues.append(f"line {_line_of(code, m.start())}: forbidden command \\{m.group(1)} (file or shell access)")

  depth, first_unclosed = 0, None
  for m in re.finditer(r"(?<!\\)[{}]", code):
    if m.group() == "{":
      depth += 1
      if depth == 1:
        first_unclosed = m.start()
    else:
      depth -= 1
      if depth < 0:
        issues.append(f"line {_line_of(code, m.start())}: unbalanced braces, '}}' without a matching '{{'")
        depth = 0
  if depth > 0:
    issues.append(f"line {_line_of(code, first_unclosed)}: unbalanced braces, {depth} '{{' never closed")

  stack: list[tuple[str, int]] = []
  for m in _ENV_RE.finditer(code):
    kind, env, line = m.group(1), m.group(2).strip(), _line_of(code, m.start())
    if kind == "begin":
      stack.append((env, line))
    elif stack and stack[-1][0] == env:
      stack.pop()
    elif any(e == env for e, _ in stack):
      while stack and stack[-1][0] != env:
        open_env, open_line = stack.pop()
        issues.append(f"line {open_line}: \\begin{{{open_env}}} never closed before \\end{{{env}}} (line {line})")
      stack.pop()
    else:
      issues.append(f"line {line}: \\end{{{env}}} without matching \\begin{{{env}}}")
  for env, line in stack:
    issues.append(f"line {line}: \\begin{{{env}}} never closed")

  body_start = code.find("\\begin{document}")
  if body_start != -1:
    first_line = _line_of(code, body_start)
    tab_depth = 0
    for n, line in enumerate(code.splitlines(), start=1):
      if n <= first_line:
        continue
      if any(f"\\begin{{{e}}}" in line for e in _TABULAR_ENVS):
        tab_depth += 1
      if any(f"\\end{{{e}}}" in line for e in _TABULAR_ENVS):
        tab_depth = max(0, tab_depth - 1)
        continue
      in_math = re.search(r"(?<!\\)\$", line) is not None
      checks = [("#", r"\#")] + ([] if in_math else [("_", r"\_")]) + ([] if tab_depth else [("&", r"\&")])
      for char, fix in checks:
        if re.search(r"(?<!\\)" + re.escape(char), line):
          issues.append(f"line {n}: unescaped '{char}' (write {fix})")
  return issues
