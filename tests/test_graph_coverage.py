import os

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfaccess.graph import build_graph, route_after_coverage
from pdfaccess.nodes import coverage as cov


def test_coverage_is_a_node_after_inspect_and_routes_like_before():
    graph = build_graph().get_graph()
    edges = {(e.source, e.target) for e in graph.edges}
    assert "coverage" in graph.nodes
    assert ("inspect", "coverage") in edges
    assert ("coverage", "ocr") in edges and ("coverage", "tag") in edges
    assert ("coverage", "solve") in edges              # a fully tagged file keeps its tags
    assert ("inspect", "tag") not in edges and ("inspect", "ocr") not in edges


def test_an_untagged_file_still_goes_to_tag(tmp_path, monkeypatch):
    path = str(tmp_path / "a.pdf")
    pdf = canvas.Canvas(path, pagesize=letter)
    pdf.drawString(72, 72, "some text")
    pdf.showPage()
    pdf.save()
    state = {"input_path": path, "scanned_pages": []}
    state.update(cov.coverage(state))
    assert state["coverage"]["verdict"] == "untagged"
    assert route_after_coverage(state) == "tag"


def test_coverage_never_changes_the_input_or_the_working_file(tmp_path, monkeypatch):
    path = str(tmp_path / "a.pdf")
    pdf = canvas.Canvas(path, pagesize=letter)
    pdf.drawString(72, 72, "some text")
    pdf.showPage()
    pdf.save()
    before = open(path, "rb").read()
    state = {"input_path": path, "working_pdf": path}
    update = cov.coverage(state)
    assert set(update) == {"coverage", "notes"}       # it never touches input_path or working_pdf
    assert open(path, "rb").read() == before
    assert os.path.getsize(path) == len(before)
