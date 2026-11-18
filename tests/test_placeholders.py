import pikepdf
from pikepdf import Array, Dictionary, Name

from pdfaccess.nodes.placeholders import GENERIC_ALT, OUR_PLACEHOLDER, placeholders


def make_pdf(path, alt):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    page = pdf.pages[0]
    figure = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure, Pg=page.obj))
    if alt is not None:
        figure.Alt = pikepdf.String(alt)
    pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=Array([figure])))
    pdf.save(path)


def read_alt(path):
    with pikepdf.open(path) as pdf:
        return str(pdf.Root.StructTreeRoot.K[0].get("/Alt", ""))


def test_generic_labels_are_recognised():
    for label in ["image 1", "Image 12", "figure", "Picture 3", "", "  "]:
        assert GENERIC_ALT.match(label)
    for label in ["Bar chart of exam scores by section", "Photo of the lab"]:
        assert not GENERIC_ALT.match(label)


def test_placeholder_replaces_generic_alt_and_is_counted(tmp_path):
    path = str(tmp_path / "a.pdf")
    make_pdf(path, "image 1")
    result = placeholders({"working_pdf": path, "agent_issues": []})
    assert OUR_PLACEHOLDER.match(read_alt(path))
    assert read_alt(path) == "Image on page 1. No description available yet."
    assert result["placeholders_pending"] == 1
    assert result["agent_issues"][0]["id"] == "agent:chart-descriptions-pending"


def test_real_description_is_never_overwritten(tmp_path):
    path = str(tmp_path / "b.pdf")
    make_pdf(path, "Bar chart of exam scores by section")
    result = placeholders({"working_pdf": path, "agent_issues": []})
    assert read_alt(path) == "Bar chart of exam scores by section"
    assert result["placeholders_pending"] == 0


def test_running_twice_changes_nothing_more(tmp_path):
    path = str(tmp_path / "c.pdf")
    make_pdf(path, None)
    placeholders({"working_pdf": path, "agent_issues": []})
    again = placeholders({"working_pdf": path, "agent_issues": []})
    assert again["placeholders_pending"] == 1 and again["notes"] == []
