import pikepdf
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfaccess.nodes.placeholders import placeholder_figures

PLACEHOLDER = "Image on page {}. No description available yet."


def make_pdf(path, figures, pages=2):
    """figures: list of (kind, page_number_from_1, alt) in reading order. Builds a tiny tagged PDF."""
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for _ in range(pages):
        pdf.drawString(72, 72, "text")
        pdf.showPage()
    pdf.save()
    with pikepdf.open(str(path), allow_overwriting_input=True) as doc:
        children = []
        for kind, page, alt in figures:
            elem = pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name("/" + kind), Pg=doc.pages[page - 1].obj)
            if alt is not None:
                elem.Alt = pikepdf.String(alt)
            children.append(doc.make_indirect(elem))
        root = pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot,
                                  K=pikepdf.Array([doc.make_indirect(pikepdf.Dictionary(
                                      Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=pikepdf.Array(children)))]))
        doc.Root.StructTreeRoot = doc.make_indirect(root)
        doc.save(str(path))
    return str(path)


def test_a_pdf_without_tags_gives_an_empty_list(tmp_path):
    path = str(tmp_path / "a.pdf")
    c = canvas.Canvas(path, pagesize=letter); c.drawString(72, 72, "x"); c.showPage(); c.save()
    assert placeholder_figures(path) == []


def test_a_placeholder_figure_is_listed_with_its_page(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 2, PLACEHOLDER.format(2))])
    found = placeholder_figures(path)
    assert len(found) == 1
    assert found[0]["page"] == 2


def test_a_figure_with_a_real_description_is_not_listed(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, "A bar chart of sales by region.")])
    assert placeholder_figures(path) == []


def test_a_figure_with_a_fake_label_is_not_listed(tmp_path):
    # the placeholders node replaces fake labels first, so this function only lists our own placeholders
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, "image 3")])
    assert placeholder_figures(path) == []


def test_other_kinds_of_elements_are_ignored(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("P", 1, PLACEHOLDER.format(1)), ("Table", 1, PLACEHOLDER.format(1))])
    assert placeholder_figures(path) == []


def test_figures_come_back_in_reading_order(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, PLACEHOLDER.format(1)),
                                         ("Figure", 1, PLACEHOLDER.format(1)),
                                         ("Figure", 2, PLACEHOLDER.format(2))])
    assert [item["page"] for item in placeholder_figures(path)] == [1, 1, 2]


def test_the_objgen_finds_the_same_figure_again_after_reopening(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, PLACEHOLDER.format(1)), ("Figure", 2, PLACEHOLDER.format(2))])
    second = placeholder_figures(path)[1]
    with pikepdf.open(path) as doc:
        elem = doc.get_object(second["objgen"])
        assert str(elem.Alt) == PLACEHOLDER.format(2)
