import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name

from pdfaccess.graph import build_graph, route_after_tag
from pdfaccess.nodes import carry_over as co

PLACEHOLDER = "Image on page 1. No description available yet."


def make_pdf(path, figures, pages=1):
    """figures: list of (page, (x, y, width, height), alt, kind). Each one is a small picture drawn inside marked
    content with its own MCID, and a tag of `kind` that points to it, the way real tagged PDFs are built."""
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(612, 792))
    image = pikepdf.Stream(pdf, b"\x80" * 3, Type=Name.XObject, Subtype=Name.Image, Width=1, Height=1,
                           ColorSpace=Name.DeviceRGB, BitsPerComponent=8)
    streams = {n: [] for n in range(1, pages + 1)}
    mcid_on_page = {n: 0 for n in range(1, pages + 1)}
    tags = []
    for page, (x, y, width, height), alt, kind in figures:
        mcid = mcid_on_page[page]
        mcid_on_page[page] += 1
        streams[page].append(f"/{kind} <</MCID {mcid}>> BDC q {width} 0 0 {height} {x} {y} cm /Im0 Do Q EMC")
        tag = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name("/" + kind), Pg=pdf.pages[page - 1].obj, K=mcid))
        if alt is not None:
            tag.Alt = pikepdf.String(alt)
        tags.append(tag)
    for number, page in enumerate(pdf.pages, start=1):
        page.obj.Resources = Dictionary(XObject=Dictionary(Im0=image))
        page.obj.Contents = pikepdf.Stream(pdf, "\n".join(streams[number]).encode())
    pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=Array(tags)))
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(str(path))
    return str(path)


def alts(path):
    with pikepdf.open(path) as pdf:
        return [str(tag["/Alt"]) if "/Alt" in tag else None for tag in pdf.Root.StructTreeRoot.K]


def run(tmp_path, original_figures, new_figures, pages=1):
    original = make_pdf(tmp_path / "original.pdf", original_figures, pages)
    new = make_pdf(tmp_path / "new.pdf", new_figures, pages)
    result = co.carry_over({"input_path": original, "working_pdf": new})
    return alts(new), result["notes"][:1]          # the first note is about image descriptions


# ---------------------------------------------------------------- reading and matching

def test_read_figures_finds_page_and_rectangle(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, (100, 500, 200, 100), "A chart", "Figure")])
    [figure] = co.read_figures(path)
    assert figure["page"] == 1 and figure["alt"] == "A chart"
    assert [round(v) for v in figure["rect"]] == [100, 192, 300, 292]     # x0, top, x1, bottom (top from page top)


def test_overlap():
    assert co.overlap((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert co.overlap((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0
    assert co.overlap((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(1 / 3)


# ---------------------------------------------------------------- the node

def test_a_real_description_is_copied_onto_the_overlapping_new_figure(tmp_path):
    new_alts, notes = run(tmp_path, [(1, (100, 500, 200, 100), "Bar chart of 2023 sales by region", "Figure")],
                          [(1, (102, 498, 198, 104), PLACEHOLDER, "Figure")])
    assert new_alts == ["Bar chart of 2023 sales by region"]
    assert notes == ["Carried over 1 of 1 image descriptions from the original."]


def test_two_new_figures_on_one_original_copies_nothing(tmp_path):
    new_alts, notes = run(tmp_path, [(1, (100, 500, 200, 100), "Photo of the lab", "Figure")],
                          [(1, (100, 500, 200, 100), None, "Figure"), (1, (100, 500, 200, 100), None, "Figure")])
    assert new_alts == [None, None]
    assert "could not be matched with confidence" in notes[0]


@pytest.mark.parametrize("junk", ["image 3", "ﾷ ﾷ ﾷ", PLACEHOLDER, None])
def test_junk_or_missing_descriptions_are_not_copied(tmp_path, junk):
    new_alts, notes = run(tmp_path, [(1, (100, 500, 200, 100), junk, "Figure")], [(1, (100, 500, 200, 100), None, "Figure")])
    assert new_alts == [None]
    assert notes == ["The original had no real image descriptions to carry over."]


def test_a_real_description_on_the_new_figure_is_not_overwritten(tmp_path):
    new_alts, _ = run(tmp_path, [(1, (100, 500, 200, 100), "Old description", "Figure")],
                      [(1, (100, 500, 200, 100), "Newer real description", "Figure")])
    assert new_alts == ["Newer real description"]


def test_a_figure_on_another_page_is_not_matched(tmp_path):
    new_alts, notes = run(tmp_path, [(1, (100, 500, 200, 100), "Photo of the lab", "Figure")],
                          [(2, (100, 500, 200, 100), None, "Figure")], pages=2)
    assert new_alts == [None]
    assert "1 could not be matched" in notes[0]


def test_tags_that_are_not_figures_are_untouched(tmp_path):
    new_alts, _ = run(tmp_path, [(1, (100, 500, 200, 100), "Photo of the lab", "Figure")],
                      [(1, (100, 500, 200, 100), None, "Span")])
    assert new_alts == [None]


def test_a_broken_file_never_raises_and_says_so(tmp_path):
    original = make_pdf(tmp_path / "original.pdf", [(1, (100, 500, 200, 100), "Photo of the lab", "Figure")])
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"this is not a pdf")
    result = co.carry_over({"input_path": original, "working_pdf": str(broken)})
    assert result["notes"][0].startswith("Image descriptions from the original could not be carried over")
    assert result["notes"][1].startswith("Heading levels from the original could not be carried over")
    assert broken.read_bytes() == b"this is not a pdf"


# ---------------------------------------------------------------- routing and graph

@pytest.mark.parametrize("state, path", [
    ({"coverage": {"verdict": "badly"}}, "carry_over"),
    ({"coverage": {"verdict": "partly"}}, "carry_over"),
    ({"coverage": {"verdict": "untagged"}}, "solve"),
    ({"coverage": {"verdict": "fully"}}, "solve"),
    ({"coverage": None}, "solve"),
    ({"coverage": "partly"}, "solve"),
    ({}, "solve"),
])
def test_route_after_tag(state, path):
    assert route_after_tag(state) == path


def test_graph_runs_carry_over_between_tag_and_solve():
    edges = {(e.source, e.target) for e in build_graph().get_graph().edges}
    assert ("tag", "carry_over") in edges and ("carry_over", "solve") in edges
    assert ("tag", "solve") in edges                       # untagged files still go straight on
