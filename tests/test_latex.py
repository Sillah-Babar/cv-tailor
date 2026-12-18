"""Renderer: CV markdown -> resume.cls LaTeX, and the LaTeX safety/validity checker."""
import pytest

from cv_tailor.latex import TemplateError, check_latex, escape_latex, render_body, render_cv

TEMPLATE = r"""\documentclass{resume}
\name{Test Person}
\begin{document}
{\bf Email: t@example.com}
\begin{rSection}{OLD}
old content
\end{rSection}
\end{document}
"""


def test_escape_latex_escapes_characters_that_break_pdflatex():
    assert escape_latex("R&D 100% $5 #1 a_b {x} ~ ^") == (
        r"R\&D 100\% \$5 \#1 a\_b \{x\} \textasciitilde{} \textasciicircum{}"
    )


def test_escape_latex_escapes_backslash():
    assert escape_latex(r"C:\temp") == r"C:\textbackslash{}temp"


def test_experience_entry_matches_template_style():
    md = (
        "# EXPERIENCE\n"
        "## ML Engineer | Jan 2025 -- Present\n"
        "### Acme [Python, RAG] | Oulu, Finland\n"
        "- Built a **RAG** service for 5 teams & cut costs by 30%\n"
        "- Wrote C# tools\n"
    )
    assert render_body(md) == (
        "\\begin{rSection}{EXPERIENCE}\n"
        "\\textbf{ML Engineer} \\hfill Jan 2025 -- Present\\\\\n"
        "\\textbf{Acme} [Python, RAG] \\hfill \\textit{Oulu, Finland}\n"
        "\\begin{itemize}\n"
        "\\itemsep -3pt\n"
        "\\item Built a \\textbf{RAG} service for 5 teams \\& cut costs by 30\\%\n"
        "\\item Wrote C\\# tools\n"
        "\\end{itemize}\n"
        "\\end{rSection}"
    )


def test_second_entry_in_a_section_is_separated_by_a_blank_line():
    md = "# EXPERIENCE\n## A | 2024\n- x\n## B | 2023\n- y\n"
    body = render_body(md)
    assert "\\end{itemize}\n\n\\textbf{B} \\hfill 2023\\\\" in body


def test_bullets_without_entries_become_plain_section_items():
    md = "# PROJECTS\n- **Lip Reading in Urdu**: built a model\n"
    assert render_body(md) == (
        "\\begin{rSection}{PROJECTS}\n"
        "\\item \\textbf{Lip Reading in Urdu}: built a model\n"
        "\\end{rSection}"
    )


def test_plain_lines_become_lines_with_optional_right_text():
    md = "# Education\n**MSc Computer Science**, University of Oulu | 2025 - present\nApplied Computing major.\n"
    assert render_body(md) == (
        "\\begin{rSection}{Education}\n"
        "\\textbf{MSc Computer Science}, University of Oulu \\hfill 2025 - present\\\\\n"
        "Applied Computing major.\\\\\n"
        "\\end{rSection}"
    )


def test_italic_and_section_title_escaping():
    md = "# Licenses & Certifications\n- *IELTS* band 8\n"
    assert render_body(md) == (
        "\\begin{rSection}{Licenses \\& Certifications}\n"
        "\\item \\textit{IELTS} band 8\n"
        "\\end{rSection}"
    )


def test_line_starting_with_bracket_is_guarded_after_a_line_break():
    # After "\\" a line starting with "[" would be read as \\[<length>] and break the build.
    md = "# Skills\nPython | expert\n[Tools] Docker, Git\n"
    assert "\n{}[Tools] Docker, Git\\\\" in render_body(md)


def test_links_render_as_plain_text_because_template_has_no_hyperref():
    md = "# Additional\n- Articles on [Medium](https://medium.com/@a_b)\n"
    assert "\\item Articles on Medium (https://medium.com/@a\\_b)" in render_body(md)


def test_text_before_first_section_is_rejected():
    with pytest.raises(ValueError):
        render_body("Some stray text\n# EXPERIENCE\n- x\n")


def test_render_cv_keeps_template_header_and_replaces_body():
    assert render_cv("# SKILLS\n- Python\n", TEMPLATE) == (
        "\\documentclass{resume}\n"
        "\\name{Test Person}\n"
        "\\begin{document}\n"
        "{\\bf Email: t@example.com}\n"
        "\n"
        "\\begin{rSection}{SKILLS}\n"
        "\\item Python\n"
        "\\end{rSection}\n"
        "\n"
        "\\end{document}\n"
    )


def test_render_cv_requires_an_rsection_template():
    with pytest.raises(TemplateError):
        render_cv("# SKILLS\n- Python\n", "\\documentclass{article}\n\\begin{document}\nHi\n\\end{document}\n")


def test_rendered_cv_passes_the_checker():
    md = "# EXPERIENCE\n## Dev & Ops | 2024\n### Firm_1 [C#] | 100% remote\n- Saved $5k & 20% time\n"
    assert check_latex(render_cv(md, TEMPLATE)) == []


# ---------------------------------------------------------------- checker --

def _doc(body: str) -> str:
    return "\\documentclass{resume}\n\\newcommand{\\tab}[1]{\\rlap{#1}}\n\\begin{document}\n" + body + "\n\\end{document}\n"


def test_checker_accepts_clean_document_with_comments_and_escapes():
    assert check_latex(_doc("% a comment with { and &\nR\\&D \\{ok\\} 50\\%\n")) == []


def test_checker_reports_unbalanced_braces():
    issues = check_latex(_doc("\\textbf{unclosed\n"))
    assert any("brace" in i for i in issues)


def test_checker_reports_end_without_begin_like_the_real_cv_bug():
    body = "\\begin{rSection}{Certs}\n\\item IELTS\n\\end{itemize}\n\\end{rSection}"
    issues = check_latex(_doc(body))
    assert any("\\end{itemize}" in i and "without" in i for i in issues)


def test_checker_reports_environment_never_closed():
    issues = check_latex(_doc("\\begin{itemize}\n\\item x\n"))
    assert any("\\begin{itemize}" in i and "never closed" in i for i in issues)


def test_checker_handles_end_split_across_lines():
    assert check_latex(_doc("\\begin{rSection}{P}\n\\item x\n\\end\n{rSection}")) == []


@pytest.mark.parametrize("command", ["\\input{/etc/passwd}", "\\include{x}", "\\immediate\\write18{ls}", "\\openin5=x", "\\catcode`\\@=11"])
def test_checker_forbids_file_and_shell_commands(command):
    issues = check_latex(_doc(command))
    assert any("forbidden" in i for i in issues)


@pytest.mark.parametrize("text,char", [("R&D team", "&"), ("item #1", "#"), ("snake_case", "_")])
def test_checker_reports_unescaped_special_characters_in_body(text, char):
    issues = check_latex(_doc(text))
    assert any(f"unescaped '{char}'" in i for i in issues)


def test_checker_allows_ampersand_inside_tabular():
    assert check_latex(_doc("\\begin{tabular}{ll}\na & b\\\\\n\\end{tabular}")) == []


def test_checker_ignores_macro_parameters_in_preamble():
    assert check_latex(_doc("ok")) == []
