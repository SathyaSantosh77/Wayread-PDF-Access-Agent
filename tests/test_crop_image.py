import io

import pytest
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pdfaccess.pdf_images import crop_image, find_images


def make_pdf(path):
    """Page 1: a red picture, 144 x 72 points. Page 2: a blue picture, 100 x 100 points."""
    pdf = canvas.Canvas(str(path), pagesize=letter)
    pdf.drawString(72, 72, "some text on the page")
    pdf.drawImage(ImageReader(Image.new("RGB", (60, 30), "red")), 100, 500, width=144, height=72)
    pdf.showPage()
    pdf.drawImage(ImageReader(Image.new("RGB", (50, 50), "blue")), 200, 300, width=100, height=100)
    pdf.showPage()
    pdf.save()
    return str(path)


def crop(tmp_path, which):
    path = make_pdf(tmp_path / "a.pdf")
    picture = find_images(path)[which]
    return Image.open(io.BytesIO(crop_image(path, picture)))


def test_returns_png_bytes(tmp_path):
    path = make_pdf(tmp_path / "a.pdf")
    data = crop_image(path, find_images(path)[0])
    assert isinstance(data, bytes)
    assert data.startswith(b"\x89PNG")


def test_a_stored_picture_is_used_with_its_own_pixels_not_re_drawn(tmp_path):
    image = crop(tmp_path, 0)               # stored as 60 x 30 pixels, drawn 144 x 72 points
    assert image.size == (60, 30)


def test_a_picture_with_text_over_it_is_re_drawn_at_150_dpi(tmp_path):
    path = str(tmp_path / "over.pdf")
    pdf = canvas.Canvas(path, pagesize=letter)
    pdf.drawImage(ImageReader(Image.new("RGB", (60, 30), "white")), 100, 500, width=144, height=72)
    pdf.setFillColorRGB(0, 0, 0)
    pdf.rect(100, 500, 144, 72, fill=1)     # drawn over the whole picture: the stored pixels are not what is seen
    pdf.showPage()
    pdf.save()
    image = Image.open(io.BytesIO(crop_image(path, find_images(path)[0])))
    assert image.width == pytest.approx(300, abs=3) and image.height == pytest.approx(150, abs=3)   # 2 x 1 inch


def test_a_picture_drawn_upside_down_is_re_drawn(tmp_path):
    path = str(tmp_path / "flip.pdf")
    top_red = Image.new("RGB", (60, 30), "blue")
    top_red.paste((255, 0, 0), (0, 0, 60, 15))
    pdf = canvas.Canvas(path, pagesize=letter)
    pdf.translate(100, 572)
    pdf.scale(1, -1)                        # flipped: the stored top is drawn at the bottom
    pdf.drawImage(ImageReader(top_red), 0, 0, width=144, height=72)
    pdf.showPage()
    pdf.save()
    image = Image.open(io.BytesIO(crop_image(path, find_images(path)[0]))).convert("RGB")
    assert image.width == pytest.approx(300, abs=3)
    assert image.getpixel((10, 5))[2] > 200                  # what the page shows: blue at the top


def test_the_crop_shows_the_picture_not_the_rest_of_the_page(tmp_path):
    image = crop(tmp_path, 0).convert("RGB")
    r, g, b = image.getpixel((image.width // 2, image.height // 2))
    assert r > 200 and g < 60 and b < 60    # the middle is red


def test_a_picture_on_page_two_is_cut_from_page_two(tmp_path):
    image = crop(tmp_path, 1).convert("RGB")
    r, g, b = image.getpixel((image.width // 2, image.height // 2))
    assert b > 200 and r < 60 and g < 60    # the middle is blue


def test_a_picture_that_reaches_past_the_page_edge_is_cut_to_the_page(tmp_path):
    path = str(tmp_path / "bleed.pdf")
    pdf = canvas.Canvas(path, pagesize=letter)
    pdf.drawImage(ImageReader(Image.new("RGB", (60, 30), "red")), -10, 500, width=632, height=72)   # 10 pt past each side
    pdf.showPage()
    pdf.save()
    image = Image.open(io.BytesIO(crop_image(path, find_images(path)[0])))
    assert image.width == pytest.approx(612 / 72 * 150, abs=3)        # the page width, not the picture's
