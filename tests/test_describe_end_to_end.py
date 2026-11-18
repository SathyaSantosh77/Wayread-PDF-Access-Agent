"""The whole graph on a PDF that holds a picture of a chart, with a FAKE Ollama server standing in for the model.
Skipped unless the free tools are installed (opendataloader-pdf needs Java, plus veraPDF)."""
import json
import os
import shutil

import pikepdf
import pytest
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from fake_ollama import FakeOllama
from pdfaccess.cli import run
from pdfaccess.tree import tree_lines

have_tools = shutil.which("opendataloader-pdf") and (os.environ.get("VERAPDF_CLASSPATH") or shutil.which("verapdf"))
pytestmark = pytest.mark.skipif(not have_tools, reason="needs opendataloader-pdf and veraPDF")

BAR = {"type": "bar", "title": "Enrolment", "x_label": "Faculty", "y_label": "Students",
       "categories": ["Science", "Arts"], "values": [1200, 900]}


def make_chart_pdf(path):
    pdf = canvas.Canvas(str(path), pagesize=letter)
    pdf.setFont("Helvetica-Bold", 20)
    pdf.drawString(72, 720, "Week 3: Enrolment")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(72, 690, "Enrolment by faculty is shown in the chart below, with the figures listed for each faculty.")
    pdf.drawImage(ImageReader(Image.new("RGB", (300, 200), "steelblue")), 72, 450, width=300, height=200)
    pdf.drawString(72, 420, "Source: registrar office, fall term. Numbers are headcounts.")
    pdf.showPage()
    pdf.save()
    return str(path)


def figure_alts(path):
    found = []
    with pikepdf.open(path) as pdf:
        def walk(node):
            if isinstance(node, pikepdf.Array):
                for child in node:
                    walk(child)
            elif isinstance(node, pikepdf.Dictionary):
                if str(node.get("/S")) == "/Figure":
                    found.append(str(node.get("/Alt", "")))
                if "/K" in node:
                    walk(node.K)
        walk(pdf.Root.StructTreeRoot)
    return found


def test_a_chart_picture_gets_an_ai_labelled_description(tmp_path):
    src = make_chart_pdf(tmp_path / "Week 3.pdf")
    with FakeOllama(answer=json.dumps(BAR)) as fake:
        state = run(src, lang="en-US", ollama_host=fake.url)
    alts = figure_alts(state["output_pdf"])
    assert len(alts) == 1 and not alts[0].startswith("AI-written")      # nothing extra is read aloud
    assert any("[AI-written]" in line for line in tree_lines(state["output_pdf"]))      # marked, but not spoken
    assert "AI-written" in open(state["output_report"], encoding="utf-8").read()


def test_without_ollama_the_file_is_still_fixed_and_the_placeholder_stays(tmp_path):
    src = make_chart_pdf(tmp_path / "Week 3.pdf")
    state = run(src, lang="en-US", ollama_host="http://127.0.0.1:9")          # nothing listens there
    assert figure_alts(state["output_pdf"]) == ["Image on page 1. No description available yet."]
    report = open(state["output_report"], encoding="utf-8").read()
    assert "ollama pull" in report or "Ollama" in report


def test_no_describe_switch_never_contacts_the_model(tmp_path):
    src = make_chart_pdf(tmp_path / "Week 3.pdf")
    with FakeOllama(answer=json.dumps(BAR)) as fake:
        state = run(src, lang="en-US", describe=False, ollama_host=fake.url)
        assert fake.last_request is None
    assert figure_alts(state["output_pdf"]) == ["Image on page 1. No description available yet."]
