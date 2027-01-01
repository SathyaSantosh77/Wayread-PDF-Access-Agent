import pikepdf
from reportlab.pdfgen import canvas

from pdfaccess.nodes.page_labels import page_labels
from pdfaccess.page_numbers import label_runs


def _book(tmp_path, footers, name="b.pdf"):
    """One page per footer text (None for a page with no number), with body text in the middle."""
    path = str(tmp_path / name)
    c = canvas.Canvas(path, pagesize=(612, 792))
    for footer in footers:
        c.drawString(72, 500, "Some body text on the page")
        if footer:
            c.drawString(300, 30, footer)
        c.showPage()
    c.save()
    return path


def labels(path):
    with pikepdf.open(path) as pdf:
        return [pikepdf.Page(page).label for page in pdf.pages]


def test_roman_front_matter_then_arabic_pages_get_matching_labels(tmp_path):
    path = _book(tmp_path, [None, "ii", "iii", "1", "2", "3"])
    result = page_labels({"working_pdf": path})
    assert labels(path) == ["i", "ii", "iii", "1", "2", "3"]           # the unnumbered first page counts back to i
    assert "Page labels now match the printed page numbers" in result["notes"][0]


def test_numbers_that_do_not_count_up_give_no_labels(tmp_path):
    path = _book(tmp_path, ["7", "3", "12", "5"])
    assert page_labels({"working_pdf": path}) == {}
    with pikepdf.open(path) as pdf:
        assert "/PageLabels" not in pdf.Root


def test_plain_one_two_three_or_existing_labels_are_left_alone(tmp_path):
    assert page_labels({"working_pdf": _book(tmp_path, ["1", "2", "3"])}) == {}
    path = _book(tmp_path, ["ii", "iii", "iv"], name="c.pdf")
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=[0, pikepdf.Dictionary(S=pikepdf.Name.D, St=10)])
        pdf.save(path)
    assert page_labels({"working_pdf": path}) == {}


def test_a_single_stray_number_does_not_make_a_run():
    assert label_runs([{("D", 5)}, set(), set()]) is None
    assert label_runs([set(), {("D", 2)}, {("D", 3)}]) == [(0, "D", 1)]


def test_a_cover_before_page_one_gets_an_empty_label_and_page_3_of_12_is_read(tmp_path):
    path = _book(tmp_path, [None, None, "i", "ii", "Report title 1 / 3", "Report title 2 / 3", "Report title 3 / 3"])
    page_labels({"working_pdf": path})
    assert labels(path) == ["", "", "i", "ii", "1", "2", "3"]


def test_a_number_far_from_the_footer_words_counts_but_a_version_number_does_not(tmp_path):
    from pdfaccess.page_numbers import printed_numbers
    path = str(tmp_path / "f.pdf")
    c = canvas.Canvas(path, pagesize=(612, 792))
    c.drawString(90, 30, "Congressional Research Service")
    c.drawString(520, 30, "4")
    c.showPage()
    c.drawString(90, 30, "IF12725 VERSION 1 NEW")
    c.showPage()
    c.save()
    assert printed_numbers(path) == [{("D", 4)}, set()]
