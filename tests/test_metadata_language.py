import pikepdf
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfaccess.nodes.metadata import metadata

ENGLISH = ("The committee met on Tuesday to review the annual budget. Members discussed the costs of the new "
           "library building and agreed that the project should continue. The report will be published next month "
           "and copies will be sent to every school in the district.")
GERMAN = ("Der Ausschuss hat sich am Dienstag getroffen, um den Jahreshaushalt zu prüfen. Die Mitglieder sprachen "
          "über die Kosten des neuen Bibliotheksgebäudes und waren sich einig, dass das Projekt weitergeführt "
          "werden soll. Der Bericht wird im nächsten Monat veröffentlicht.")
FRENCH = ("Le comité s'est réuni mardi pour examiner le budget annuel. Les membres ont discuté des coûts du nouveau "
          "bâtiment de la bibliothèque et ont convenu que le projet devait continuer. Le rapport sera publié le mois "
          "prochain et des copies seront envoyées à toutes les écoles.")


def make_pdf(path, text, lang=None):
    pdf = canvas.Canvas(str(path), pagesize=letter)
    words, line, y = text.split(), "", 740
    for word in words:                               # wrap the text into lines
        if len(line) + len(word) > 80:
            pdf.drawString(72, y, line)
            line, y = "", y - 16
        line += word + " "
    pdf.drawString(72, y, line)
    pdf.save()
    if lang is not None:
        with pikepdf.open(str(path), allow_overwriting_input=True) as doc:
            doc.Root.Lang = pikepdf.String(lang)
            doc.save(str(path))
    return str(path)


def run(path, **state):
    result = metadata(dict({"working_pdf": path, "input_path": path}, **state))
    with pikepdf.open(path) as pdf:
        return str(pdf.Root.get("/Lang", "")), result["language_note"]


@pytest.mark.parametrize("text, lang", [(ENGLISH, "en-GB"), (GERMAN, "de-DE"), (ENGLISH, "EN")])
def test_the_authors_tag_is_kept_when_the_text_agrees(tmp_path, text, lang):
    found, note = run(make_pdf(tmp_path / "a.pdf", text, lang))
    assert found == lang                           # the full tag is kept: en-GB stays en-GB
    assert "kept from the original file" in note


def test_a_clearly_wrong_tag_is_replaced_and_the_note_says_so(tmp_path):
    found, note = run(make_pdf(tmp_path / "a.pdf", FRENCH, "en-US"))
    assert found == "fr"
    assert note.startswith("The file said en-US but the text reads as fr")


def test_the_authors_tag_is_kept_when_there_is_too_little_text(tmp_path):
    found, note = run(make_pdf(tmp_path / "a.pdf", "Le comité.", "en-US"))
    assert found == "en-US"
    assert "kept from the original file" in note


@pytest.mark.parametrize("bad", ["English", "x-unknown", ""])
def test_an_invalid_tag_is_replaced_by_detection(tmp_path, bad):
    found, note = run(make_pdf(tmp_path / "a.pdf", ENGLISH, bad))
    assert found == "en"
    assert "detected as en" in note


def test_the_language_the_user_asked_for_wins(tmp_path):
    found, note = run(make_pdf(tmp_path / "a.pdf", FRENCH, "en-US"), lang="de")
    assert found == "de"
    assert "as you asked" in note


def test_a_repair_round_keeps_the_first_rounds_decision(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", FRENCH, "en-US")
    found, first_note = run(path)                  # first round: replaced with fr
    found_again, second_note = run(path, attempts=1, language_note=first_note)
    assert found == found_again == "fr"
    assert second_note == first_note
