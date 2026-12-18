"""Deterministic review routing and keyword coverage."""
import pytest

from cv_tailor.review import decide_route, facts_not_in_profile, keyword_coverage


@pytest.mark.parametrize("decision,rounds,max_rounds,expected", [
    ("approved", 1, 3, "approved"),
    ("approved", 3, 3, "approved"),
    ("revise", 1, 3, "revise"),
    ("revise", 3, 3, "limit_reached"),
    (None, 1, 3, "revise"),
    (None, 3, 3, "limit_reached"),
    ("something odd", 2, 3, "revise"),
])
def test_decide_route(decision, rounds, max_rounds, expected):
    assert decide_route(decision, rounds, max_rounds) == expected


def test_keyword_coverage_is_case_insensitive_and_whole_word():
    covered, missing, ratio = keyword_coverage(["Python", "RAG", "Kubernetes", "Go"], "Built RAG systems in python on Google Cloud")
    assert covered == ["Python", "RAG"]
    assert missing == ["Kubernetes", "Go"]
    assert ratio == 0.5


def test_keyword_coverage_handles_symbols_in_keywords():
    covered, missing, _ = keyword_coverage(["C++", "CI/CD", "C#"], "Expert in C++ and CI/CD pipelines")
    assert covered == ["C++", "CI/CD"]
    assert missing == ["C#"]


def test_keyword_coverage_with_no_keywords_is_none():
    assert keyword_coverage([], "anything") == ([], [], None)


PROFILE = ("AI Developer | January 2024 -- 2025\nML Engineer | July 2023 - Jan 2025\n"
           "- Handles about 5,000 requests per day; hit rate 21% to 34%; 2,000 pages; GPT-4.1; CGPA-3.6/4")


def test_month_and_year_that_the_profile_does_not_give_are_reported():
    assert facts_not_in_profile("## AI Developer | Jan 2024 -- Dec 2024", PROFILE) == ["Dec 2024"]


def test_month_names_match_in_short_and_long_form():
    cv = "## ML Engineer | Jul 2023 -- January 2025\n## AI Developer | Jan 2024 -- 2025"
    assert facts_not_in_profile(cv, PROFILE) == []


def test_numbers_that_the_profile_does_not_contain_are_reported():
    cv = "- 5,000 requests per day; hit rate from 21% to 35%; 10 years of Rust"
    assert facts_not_in_profile(cv, PROFILE) == ["35", "10"]


def test_numbers_match_with_or_without_separators_and_decimals():
    assert facts_not_in_profile("- 2000 pages with GPT-4.1, CGPA 3.6/4", PROFILE) == []


def test_unknown_month_and_year_is_reported_once():
    assert facts_not_in_profile("## Founder | Mar 2027 -- Present", PROFILE) == ["Mar 2027"]
