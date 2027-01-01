from pdfaccess.nodes.metadata import find_other_languages
from test_carry_over_headings import make_pdf

ENGLISH = "This guide explains how students can ask for accessible course material at any time of the year."
FRENCH = "Ce guide explique comment les étudiants peuvent demander du matériel de cours accessible toute l'année."


def test_a_long_french_paragraph_in_an_english_file_is_found_with_its_page(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", ENGLISH), (2, "P", ENGLISH), (2, "P", FRENCH)], pages=2)
    found = find_other_languages(path, "en-US")
    assert [(item["page"], item["lang"]) for item in found] == [(2, "fr")]


def test_a_short_phrase_in_another_language_is_left_alone(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", ENGLISH), (1, "P", "Merci beaucoup")])
    assert find_other_languages(path, "en") == []


def test_an_all_english_file_has_no_other_language(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", ENGLISH), (1, "P", ENGLISH)])
    assert find_other_languages(path, "en") == []


def test_only_paragraphs_are_judged_not_headings(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "H1", FRENCH), (1, "P", ENGLISH)])
    assert find_other_languages(path, "en") == []
