import pytest
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pdfaccess.pdf_images import MIN_SIZE, find_images

PAGE_HEIGHT = 792        # US Letter is 612 x 792 points


def make_pdf(path, pages):
    """pages: a list of pages; each page is a list of (x, y_from_bottom, width, height) pictures."""
    picture = ImageReader(Image.new("RGB", (60, 40), "steelblue"))
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for page in pages:
        pdf.drawString(72, 72, "some text on the page")
        for x, y, w, h in page:
            pdf.drawImage(picture, x, y, width=w, height=h)
        pdf.showPage()
    pdf.save()
    return str(path)


def test_a_pdf_without_pictures_gives_an_empty_list(tmp_path):
    assert find_images(make_pdf(tmp_path / "a.pdf", [[]])) == []


def test_one_picture_has_its_page_and_position(tmp_path):
    found = find_images(make_pdf(tmp_path / "a.pdf", [[(100, 500, 200, 150)]]))
    assert len(found) == 1
    item = found[0]
    assert item["page"] == 1
    assert item["x0"] == pytest.approx(100, abs=1)
    assert item["x1"] == pytest.approx(300, abs=1)
    assert item["top"] == pytest.approx(PAGE_HEIGHT - 500 - 150, abs=1)      # measured from the top of the page
    assert item["bottom"] == pytest.approx(PAGE_HEIGHT - 500, abs=1)


def test_pictures_on_one_page_come_top_to_bottom(tmp_path):
    lower_first = [(100, 100, 100, 100), (100, 500, 100, 100)]       # the second one is higher on the page
    found = find_images(make_pdf(tmp_path / "a.pdf", [lower_first]))
    assert [round(i["bottom"]) for i in found] == [PAGE_HEIGHT - 500, PAGE_HEIGHT - 100]


def test_pictures_side_by_side_come_left_to_right(tmp_path):
    right_first = [(350, 400, 100, 100), (100, 400, 100, 100)]
    found = find_images(make_pdf(tmp_path / "a.pdf", [right_first]))
    assert [round(i["x0"]) for i in found] == [100, 350]


def test_page_numbers_start_at_one_and_follow_the_pdf(tmp_path):
    found = find_images(make_pdf(tmp_path / "a.pdf", [[], [(100, 500, 100, 100)], [(100, 500, 100, 100)]]))
    assert [i["page"] for i in found] == [2, 3]


def test_the_same_picture_drawn_twice_is_listed_twice(tmp_path):
    twice = [(100, 500, 100, 100), (300, 500, 100, 100)]
    assert len(find_images(make_pdf(tmp_path / "a.pdf", [twice]))) == 2


def test_tiny_pictures_such_as_icons_are_ignored(tmp_path):
    small = MIN_SIZE - 10
    found = find_images(make_pdf(tmp_path / "a.pdf", [[(100, 500, small, small), (300, 500, 120, 120)]]))
    assert len(found) == 1
    assert found[0]["x0"] == pytest.approx(300, abs=1)


def test_a_picture_that_is_wide_but_short_is_ignored(tmp_path):
    assert find_images(make_pdf(tmp_path / "a.pdf", [[(100, 500, 300, MIN_SIZE - 10)]])) == []


def test_a_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_images(str(tmp_path / "nope.pdf"))
