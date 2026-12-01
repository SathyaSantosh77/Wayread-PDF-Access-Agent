"""Tests for the repair step that runs fixers, and for how it is wired into the graph."""
import pikepdf

from pdfaccess.fixers import registry
from pdfaccess.graph import build_graph
from pdfaccess.nodes.apply_fixers import apply_fixers


def _pdf_with_cidsets(path, count):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.Root.Keep = pikepdf.Array([
        pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name(f"/AAAAAA+F{i}"),
                                             CIDSet=pikepdf.Stream(pdf, b"\x10\x00")))
        for i in range(count)])
    pdf.save(path)


def _cidsets(path):
    with pikepdf.open(path) as pdf:
        return sum(1 for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and "/CIDSet" in o)


def test_the_registry_knows_the_cidset_rule():
    assert "7.21.4.2-2" in registry.REGISTRY


def test_fixer_runs_for_a_registered_rule_and_says_so(tmp_path):
    pdf = str(tmp_path / "f.pdf")
    _pdf_with_cidsets(pdf, 2)
    result = apply_fixers({"working_pdf": pdf, "work_dir": str(tmp_path), "fixable_ids": ["verapdf:7.21.4.2-2"]})
    assert _cidsets(pdf) == 0
    assert "Fixed 2" in result["notes"][0] and "7.21.4.2-2" in result["notes"][0]


def test_rules_without_a_fixer_are_left_to_other_steps(tmp_path):
    pdf = str(tmp_path / "f.pdf")
    _pdf_with_cidsets(pdf, 1)
    result = apply_fixers({"working_pdf": pdf, "work_dir": str(tmp_path), "fixable_ids": ["verapdf:7.2-34"]})
    assert result["notes"] == [] and _cidsets(pdf) == 1


def test_a_failing_fixer_is_undone_and_reported(tmp_path, monkeypatch):
    pdf = str(tmp_path / "f.pdf")
    _pdf_with_cidsets(pdf, 1)
    before = (tmp_path / "f.pdf").read_bytes()

    def broken(path):
        open(path, "wb").write(b"not a pdf")                   # damage the file, then fail
        raise RuntimeError("boom")

    monkeypatch.setitem(registry.REGISTRY, "7.21.4.2-2", ("test fixer", broken))
    result = apply_fixers({"working_pdf": pdf, "work_dir": str(tmp_path), "fixable_ids": ["verapdf:7.21.4.2-2"]})
    assert (tmp_path / "f.pdf").read_bytes() == before
    assert "undone" in result["notes"][0]


def test_a_fixer_that_breaks_the_file_is_undone(tmp_path, monkeypatch):
    pdf = str(tmp_path / "f.pdf")
    _pdf_with_cidsets(pdf, 1)
    before = (tmp_path / "f.pdf").read_bytes()

    def damaging(path):
        open(path, "wb").write(b"not a pdf")
        return 1                                               # claims success, but the file is now broken

    monkeypatch.setitem(registry.REGISTRY, "7.21.4.2-2", ("test fixer", damaging))
    result = apply_fixers({"working_pdf": pdf, "work_dir": str(tmp_path), "fixable_ids": ["verapdf:7.21.4.2-2"]})
    assert (tmp_path / "f.pdf").read_bytes() == before
    assert "could not be opened" in result["notes"][0]


def test_graph_sends_repairs_through_the_fixers_first():
    graph = build_graph().get_graph()
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("solve", "apply_fixers") in edges      # solve = metadata, placeholders, validate
    assert ("apply_fixers", "solve") in edges
    assert ("solve", "solve") not in edges         # a repair always goes through the fixers first
