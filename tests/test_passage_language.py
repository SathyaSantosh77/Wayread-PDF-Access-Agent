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


def test_only_the_french_paragraph_gets_its_own_language_and_the_report_names_it(tmp_path):
    import pikepdf
    from pdfaccess.nodes.metadata import mark_other_languages
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", ENGLISH), (2, "P", FRENCH)], pages=2)
    note = mark_other_languages(path, "en")
    assert note == "1 paragraph is in another language than the document and now says so (fr on page 2). Please check them."
    with pikepdf.open(path) as pdf:
        assert [str(tag.get("/Lang", "")) for tag in pdf.Root.StructTreeRoot.K] == ["", "fr"]


def test_an_all_english_file_gets_no_passage_language_and_no_note(tmp_path):
    import pikepdf
    from pdfaccess.nodes.metadata import mark_other_languages
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", ENGLISH)])
    assert mark_other_languages(path, "en") == ""
    with pikepdf.open(path) as pdf:
        assert "/Lang" not in pdf.Root.StructTreeRoot.K[0]


def test_the_metadata_step_marks_passages_in_the_first_round_only(tmp_path, monkeypatch):
    from pdfaccess.nodes import metadata as node
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", ENGLISH), (1, "P", FRENCH)])
    calls = []
    monkeypatch.setattr(node, "mark_other_languages", lambda p, lang: calls.append(lang) or "passage note")
    first = node.metadata({"working_pdf": path, "input_path": path, "lang": "en"})
    node.metadata({"working_pdf": path, "input_path": path, "lang": "en", "attempts": 1})
    assert calls == ["en"] and "passage note" in first["notes"]
