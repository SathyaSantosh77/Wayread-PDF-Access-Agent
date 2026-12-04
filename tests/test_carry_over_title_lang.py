import pikepdf
import pytest

from pdfaccess.nodes import carry_over as co
from pdfaccess.nodes.metadata import _title_is_missing, is_valid_lang, metadata


def make_pdf(path, lang=None, title=None):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    if lang is not None:
        pdf.Root.Lang = pikepdf.String(lang)
    if title is not None:
        pdf.docinfo["/Title"] = pikepdf.String(title)
    pdf.save(str(path))
    return str(path)


def read(path):
    with pikepdf.open(path) as pdf:
        return str(pdf.Root.get("/Lang", "")) or None, str(pdf.docinfo.get("/Title", "")) or None


def carry(tmp_path, original, new):
    a = make_pdf(tmp_path / "original.pdf", **original)
    b = make_pdf(tmp_path / "new.pdf", **new)
    note = co.carry_over({"input_path": a, "working_pdf": b})["notes"][2]      # the third note is title/language
    return read(b), note


# ---------------------------------------------------------------- the rules

@pytest.mark.parametrize("lang, valid", [("en", True), ("EN", True), ("en-US", True), ("fr-CA", True),
                                         ("x-unknown", False), ("", False), ("und", False), ("english", False)])
def test_language_tags(lang, valid):
    assert is_valid_lang(lang) == valid


@pytest.mark.parametrize("title", ["", "untitled", "Microsoft Word - report.docx", "file_1.pdf", "file_1",
                                   "Document1", "PowerPoint Presentation", "C:/reports/x", "..."])
def test_junk_titles(title):
    assert _title_is_missing(title)


@pytest.mark.parametrize("title", ["14.01SC Principles of Microeconomics, Recitation 1", "Annual report",
                                   "Sales 2022/2023", "Ετήσια έκθεση"])
def test_real_titles(title):
    assert not _title_is_missing(title)


# ---------------------------------------------------------------- carrying

def test_a_valid_language_and_a_real_title_are_copied(tmp_path):
    (lang, title), note = carry(tmp_path, {"lang": "en", "title": "Annual report"}, {})
    assert (lang, title) == ("en", "Annual report")
    assert note == "Kept the original's language (en) and title."


@pytest.mark.parametrize("bad", ["x-unknown", ""])
def test_an_invalid_language_is_not_copied(tmp_path, bad):
    (lang, _), _ = carry(tmp_path, {"lang": bad}, {})
    assert lang is None


def test_the_new_files_own_language_is_not_overwritten(tmp_path):
    (lang, _), _ = carry(tmp_path, {"lang": "en"}, {"lang": "fr"})
    assert lang == "fr"


@pytest.mark.parametrize("junk", ["Microsoft Word - report.docx", "untitled", "file_1.pdf"])
def test_junk_titles_are_not_copied(tmp_path, junk):
    (_, title), note = carry(tmp_path, {"title": junk}, {})
    assert title is None
    assert note.startswith("Title and language: nothing to carry over")


def test_the_new_files_own_real_title_is_kept(tmp_path):
    (_, title), _ = carry(tmp_path, {"title": "Old title"}, {"title": "New real title"})
    assert title == "New real title"


def test_a_broken_file_never_raises(tmp_path):
    original = make_pdf(tmp_path / "original.pdf", lang="en", title="Annual report")
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    notes = co.carry_over({"input_path": original, "working_pdf": str(broken)})["notes"]
    assert notes[2].startswith("The original's title and language could not be carried over")
    assert broken.read_bytes() == b"not a pdf"


# ---------------------------------------------------------------- metadata keeps them

def test_metadata_keeps_a_valid_language_and_a_real_title(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", lang="en", title="Annual report")
    result = metadata({"working_pdf": path, "input_path": path})
    assert read(path) == ("en", "Annual report")
    assert "kept from the original file" in result["language_note"]


def test_metadata_still_fills_a_missing_language(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", lang="x-unknown")
    metadata({"working_pdf": path, "input_path": path})
    lang, title = read(path)
    assert is_valid_lang(lang)                     # detected or the en-US default, never left invalid
    assert title == "a"                            # no real title: the file name is used, as before


def test_a_language_the_user_asked_for_still_wins(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", lang="en")
    metadata({"working_pdf": path, "input_path": path, "lang": "fr"})
    assert read(path)[0] == "fr"


def test_a_repair_round_keeps_the_first_rounds_language_note(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", lang="en")
    note = "The document language was detected as en. Please check that this is right."
    result = metadata({"working_pdf": path, "input_path": path, "attempts": 1, "language_note": note})
    assert result["language_note"] == note        # not "kept from the original": the first round set it
