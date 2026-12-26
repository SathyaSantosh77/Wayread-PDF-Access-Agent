import os
import shutil
import subprocess

import pdfplumber
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pdfaccess.nodes import ocr as ocr_module
from pdfaccess.nodes.ocr import ocr

have_ocr = shutil.which("ocrmypdf") and shutil.which("tesseract")


def make_scan(path):
    """A PDF whose only content is a picture of a page of text, like a photocopy."""
    text_pdf = str(path) + ".text.pdf"
    pdf = canvas.Canvas(text_pdf, pagesize=letter)
    pdf.setFont("Helvetica-Bold", 28)
    pdf.drawString(72, 700, "Week 3 Reading List")
    pdf.setFont("Helvetica", 16)
    pdf.drawString(72, 650, "Read chapters one and two before class.")
    pdf.showPage()
    pdf.save()
    with pdfplumber.open(text_pdf) as doc:
        picture = doc.pages[0].to_image(resolution=200).original.convert("RGB")
    pdf = canvas.Canvas(str(path), pagesize=letter)
    pdf.drawImage(ImageReader(picture), 0, 0, width=612, height=792)
    pdf.showPage()
    pdf.save()
    return str(path)


def test_without_ocrmypdf_the_scanned_pages_are_reported_not_hidden(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr_module.shutil, "which", lambda name: None)
    result = ocr({"scanned_pages": [2, 3], "working_pdf": "x.pdf", "work_dir": str(tmp_path), "agent_issues": []})
    assert "working_pdf" not in result and "ocr_pages" not in result
    issue = result["agent_issues"][0]
    assert issue["id"] == "agent:scanned-not-ocr" and "2, 3" in issue["description"]


@pytest.mark.skipif(not have_ocr, reason="needs OCRmyPDF and Tesseract")
def test_a_scanned_page_gets_real_text(tmp_path):
    scan = make_scan(tmp_path / "scan.pdf")
    with pdfplumber.open(scan) as doc:
        assert (doc.pages[0].extract_text() or "").strip() == ""          # before: no text at all
    result = ocr({"scanned_pages": [1], "working_pdf": scan, "work_dir": str(tmp_path), "agent_issues": []})
    assert result["ocr_pages"] == [1]
    with pdfplumber.open(result["working_pdf"]) as doc:
        text = doc.pages[0].extract_text()
    assert "Reading List" in text and "chapters one and two" in text


@pytest.mark.skipif(not have_ocr, reason="needs OCRmyPDF and Tesseract")
def test_an_ocr_failure_is_reported_and_the_file_is_kept(tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"this is not a pdf")
    result = ocr({"scanned_pages": [1], "working_pdf": str(broken), "work_dir": str(tmp_path), "agent_issues": []})
    assert "working_pdf" not in result
    assert result["agent_issues"][0]["id"] == "agent:ocr-failed"


have_all = have_ocr and shutil.which("opendataloader-pdf") and (os.environ.get("VERAPDF_CLASSPATH") or shutil.which("verapdf"))


@pytest.mark.skipif(not have_all, reason="needs OCRmyPDF, Tesseract, opendataloader-pdf and veraPDF")
def test_a_scanned_file_goes_through_the_whole_agent(tmp_path):
    from pdfaccess.cli import run
    from pdfaccess.nodes.placeholders import SCAN_ALT
    scan = make_scan(tmp_path / "Scanned handout.pdf")
    state = run(scan, lang="en-US", describe=False)
    assert state["ocr_pages"] == [1]
    with pdfplumber.open(state["output_pdf"]) as doc:
        assert "Reading List" in doc.pages[0].extract_text()
    assert state["placeholders_pending"] == 0                     # the scan picture is explained, not a "missing description"
    assert state["validated"] is True
    import pikepdf
    with pikepdf.open(state["output_pdf"]) as pdf:
        figure = pdf.Root.StructTreeRoot.K[0].K[0]
        assert str(figure.Alt) == SCAN_ALT.format(1)


def test_ocr_that_takes_too_long_is_stopped_and_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr_module.shutil, "which", lambda name: "ocrmypdf")

    def too_slow(command, **options):
        assert options["timeout"] == ocr_module.OCR_TIMEOUT
        raise subprocess.TimeoutExpired(command, options["timeout"])
    monkeypatch.setattr(ocr_module.subprocess, "run", too_slow)
    result = ocr({"scanned_pages": [2, 3], "working_pdf": "x.pdf", "work_dir": str(tmp_path), "agent_issues": []})
    assert "working_pdf" not in result and "ocr_pages" not in result          # the file without OCR goes on
    issue = result["agent_issues"][0]
    assert issue["id"] == "agent:ocr-timeout"
    assert issue["description"] == "OCR was stopped after 30 minutes, so these scanned pages have no readable text: 2, 3"


def test_the_packaged_program_runs_ocr_with_its_own_copy(monkeypatch):
    monkeypatch.setattr(ocr_module.sys, "frozen", True, raising=False)
    monkeypatch.setattr(ocr_module.sys, "executable", "C:/Wayread/PDFAccess.exe")
    assert ocr_module._command() == ["C:/Wayread/PDFAccess.exe", "--ocrmypdf"]
