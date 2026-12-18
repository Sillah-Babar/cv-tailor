"""Profile loading: what the CV agent knows, and which file is the LaTeX template."""
import pytest

from cv_tailor.profile import latex_to_text, load_profile

TEX = r"""\documentclass{resume}
\name{Test Person}
\begin{document}
{\bf Email: t@example.com}
% a comment
\begin{rSection}{EXPERIENCE}
\textbf{ML Engineer} \hfill Jan 2025 -- Present\\
\textbf{Acme} [Python] \hfill \textit{Oulu}
\begin{itemize}
\itemsep -3pt
\item Built \textbf{RAG} apps \& tools
\end{itemize}
\end{rSection}
\end{document}
"""


def test_latex_to_text_gives_readable_cv_text():
    assert latex_to_text(TEX) == (
        "Name: Test Person\n"
        "Email: t@example.com\n"
        "\n"
        "## EXPERIENCE\n"
        "ML Engineer | Jan 2025 -- Present\n"
        "Acme [Python] | Oulu\n"
        "- Built RAG apps & tools"
    )


def test_load_profile_finds_template_and_reads_all_text_files(tmp_path):
    (tmp_path / "resume.tex").write_text(TEX)
    (tmp_path / "notes.md").write_text("Led a team of 3 at Acme.")
    (tmp_path / "photo.png").write_bytes(b"\x89PNG")
    profile = load_profile(tmp_path)
    assert profile.template_tex == TEX
    assert profile.files == ["notes.md", "resume.tex"]
    assert "Led a team of 3 at Acme." in profile.text
    assert "- Built RAG apps & tools" in profile.text
    assert "\\textbf" not in profile.text


def test_load_profile_without_tex_template_has_no_template(tmp_path):
    (tmp_path / "cv.md").write_text("# CV\nPython developer")
    assert load_profile(tmp_path).template_tex is None


def test_load_profile_missing_folder_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_profile(tmp_path / "nope")


def test_load_profile_empty_folder_raises(tmp_path):
    with pytest.raises(ValueError):
        load_profile(tmp_path)


def test_profile_knows_the_candidate_name_from_the_template(tmp_path):
  (tmp_path / "resume.tex").write_text(TEX)
  assert load_profile(tmp_path).candidate_name == "Test Person"


def test_profile_without_template_has_no_candidate_name(tmp_path):
  (tmp_path / "cv.md").write_text("# CV\nPython developer")
  assert load_profile(tmp_path).candidate_name is None
