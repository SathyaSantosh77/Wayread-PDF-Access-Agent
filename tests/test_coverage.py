import pikepdf
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfaccess.nodes import coverage as cov

PLACEHOLDER = "Image on page 1. No description available yet."
GOOD = {"tagged": True, "tag_count": 30, "pages": 3, "pages_with_tags": 3}


def plain_pdf(path, pages=1):
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for _ in range(pages):
        pdf.drawString(72, 72, "text")
        pdf.showPage()
    pdf.save()
    return str(path)


def tagged_pdf(path, elements, pages=1, marked=True):
    """elements: list of (kind, page_number_from_1 or None or "broken", extra dict). Builds a tiny tagged PDF."""
    plain_pdf(path, pages)
    with pikepdf.open(str(path), allow_overwriting_input=True) as doc:
        children = []
        for kind, page, extra in elements:
            elem = pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name("/" + kind))
            if page == "broken":
                elem.Pg = pikepdf.String("not a page")
            elif page is not None:
                elem.Pg = doc.pages[page - 1].obj
            for key, value in (extra or {}).items():
                elem[key] = pikepdf.String(value)
            children.append(doc.make_indirect(elem))
        document = doc.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                        K=pikepdf.Array(children)))
        doc.Root.StructTreeRoot = doc.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document))
        if marked:
            doc.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
        doc.save(str(path))
    return str(path)


# ---------------------------------------------------------------- decide_verdict

@pytest.mark.parametrize("stats, failures, verdict", [
    (dict(GOOD, tagged=False), [], "untagged"),
    (dict(GOOD, tag_count=0), [], "untagged"),
    (dict(GOOD, tag_count=3), [], "badly"),                       # 1 tag per page: sparse
    (dict(GOOD, pages_with_tags=1), [], "badly"),                 # only 1 of 3 pages has tags
    (GOOD, None, "partly"),                                       # veraPDF could not check it
    (GOOD, ["7.3-1"], "fully"),                                   # only a missing alt: keep the tags, fill the gap
    (GOOD, ["7.4.2-1"], "partly"),
    (GOOD, ["7.5-1"], "partly"),
    (GOOD, ["7.1-3"], "fully"),                                   # unmarked boxes: marked as Artifacts, no re-tag
    (GOOD, [], "fully"),
    (GOOD, ["7.1-8", "5-1", "7.21.4.1-1"], "fully"),              # only metadata/font rules: fixed without re-tagging
])
def test_decide_verdict(stats, failures, verdict):
    assert cov.decide_verdict(stats, failures) == verdict


def test_decide_verdict_with_zero_pages_does_not_divide_by_zero():
    assert cov.decide_verdict({"tagged": True, "tag_count": 5, "pages": 0, "pages_with_tags": 0}, []) in {
        "badly", "partly", "fully"}


# ---------------------------------------------------------------- is_tagged

def test_is_tagged_without_a_tree(tmp_path):
    with pikepdf.open(plain_pdf(tmp_path / "a.pdf")) as pdf:
        assert cov.is_tagged(pdf) == (False, False, 0)


def test_is_tagged_with_a_tree_but_no_markinfo(tmp_path):
    with pikepdf.open(tagged_pdf(tmp_path / "a.pdf", [("P", 1, None)], marked=False)) as pdf:
        assert cov.is_tagged(pdf) == (True, False, 2)             # Document + P


def test_is_tagged_with_a_marked_tree(tmp_path):
    path = tagged_pdf(tmp_path / "a.pdf", [("H1", 1, None), ("P", 1, None), ("P", 1, None)])
    with pikepdf.open(path) as pdf:
        assert cov.is_tagged(pdf) == (True, True, 4)


# ---------------------------------------------------------------- tree_stats

def test_tree_stats_classifies_figure_alt_text(tmp_path):
    alts = ["Photo of sales rep.", "image 3", PLACEHOLDER, "ﾷ ﾷ ﾷ", "A", None, "   "]
    elements = [("Figure", 1, {"/Alt": alt} if alt is not None else None) for alt in alts]
    with pikepdf.open(tagged_pdf(tmp_path / "a.pdf", elements)) as pdf:
        kinds = [figure["alt"] for figure in cov.tree_stats(pdf)["inventory"]["figures"]]
    assert kinds == ["real", "junk", "junk", "junk", "real", "missing", "missing"]     # a single letter counts as real


def test_tree_stats_counts_headings_tables_lists_links_and_pages(tmp_path):
    elements = [("H1", 1, {"/T": "Intro"}), ("H", 2, None), ("H3", 2, None), ("Table", 1, None),
                ("L", 2, None), ("L", 2, None), ("Link", 1, None), ("P", None, None)]
    with pikepdf.open(tagged_pdf(tmp_path / "a.pdf", elements, pages=3)) as pdf:
        stats = cov.tree_stats(pdf)
    headings = stats["inventory"]["headings"]
    assert [(h["level"], h["page"]) for h in headings] == [(1, 1), (0, 2), (3, 2)]
    assert headings[0]["text"] == "Intro"
    assert (stats["inventory"]["tables"], stats["inventory"]["lists"], stats["inventory"]["links"]) == (1, 2, 1)
    assert stats["pages"] == 3 and stats["pages_with_tags"] == 2


def test_tree_stats_survives_a_broken_page_reference(tmp_path):
    with pikepdf.open(tagged_pdf(tmp_path / "a.pdf", [("Figure", "broken", {"/Alt": "A chart"})])) as pdf:
        stats = cov.tree_stats(pdf)
    assert stats["inventory"]["figures"] == [{"page": None, "alt": "real"}]


# ---------------------------------------------------------------- coverage (the node)

def _many_tags(tmp_path):
    return tagged_pdf(tmp_path / "a.pdf", [("P", 1, None)] * 4)


@pytest.mark.parametrize("failures, verdict", [([], "fully"), (None, "partly"), (["7.4.2-1"], "partly")])
def test_coverage_verdict_follows_the_checker(tmp_path, monkeypatch, failures, verdict):
    monkeypatch.setattr(cov, "structure_failures", lambda path: failures)
    result = cov.coverage({"input_path": _many_tags(tmp_path)})
    assert result["coverage"]["verdict"] == verdict
    assert isinstance(result["notes"], list) and result["notes"]


def test_untagged_file_is_untagged_and_the_checker_is_not_run(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(cov, "structure_failures", lambda path: called.append(path) or [])
    result = cov.coverage({"input_path": plain_pdf(tmp_path / "a.pdf")})
    assert result["coverage"]["verdict"] == "untagged"
    assert called == []


def test_a_missing_file_never_raises(tmp_path):
    result = cov.coverage({"input_path": str(tmp_path / "does-not-exist.pdf")})
    assert result["coverage"]["verdict"] == "untagged"
    assert isinstance(result["notes"], list)


# ---------------------------------------------------------------- structure_failures

def test_structure_failures_without_verapdf_returns_none(monkeypatch):
    monkeypatch.setattr(cov, "_command", lambda: None)
    assert cov.structure_failures("any.pdf") is None
