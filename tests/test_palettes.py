import pikepdf
import pytest

from pdfaccess.palettes import restore_palettes


def _pdf_with_palette(path, table):
    pdf = pikepdf.new()
    image = pikepdf.Stream(pdf, bytes(range(16)))
    image.Type, image.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    image.Width, image.Height, image.BitsPerComponent = 4, 4, 8
    image.ColorSpace = pikepdf.Array([pikepdf.Name.Indexed, pikepdf.Name.DeviceRGB, 255, pikepdf.String(table)])
    page = pdf.add_blank_page(page_size=(100, 100))
    page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image))
    pdf.save(path)


def _table_length(path):
    with pikepdf.open(path) as pdf:
        return len(bytes(pdf.pages[0].Resources.XObject.Im0.ColorSpace[3]))


GOOD = bytes([i % 256 for i in range(768)])


def test_a_short_table_is_replaced_by_the_original(tmp_path):
    _pdf_with_palette(tmp_path / "original.pdf", GOOD)
    _pdf_with_palette(tmp_path / "tagged.pdf", GOOD[:766])      # the tagger lost two bytes
    assert restore_palettes(str(tmp_path / "original.pdf"), str(tmp_path / "tagged.pdf")) == (1, 0)
    assert _table_length(tmp_path / "tagged.pdf") == 768


def test_a_good_table_is_left_alone(tmp_path):
    _pdf_with_palette(tmp_path / "original.pdf", GOOD)
    _pdf_with_palette(tmp_path / "tagged.pdf", GOOD)
    assert restore_palettes(str(tmp_path / "original.pdf"), str(tmp_path / "tagged.pdf")) == (0, 0)


def test_a_damaged_table_with_no_good_original_is_counted_as_failed(tmp_path):
    _pdf_with_palette(tmp_path / "original.pdf", GOOD[:766])    # damaged before we ever touched it
    _pdf_with_palette(tmp_path / "tagged.pdf", GOOD[:766])
    assert restore_palettes(str(tmp_path / "original.pdf"), str(tmp_path / "tagged.pdf")) == (0, 1)


def test_a_pdf_without_pictures_is_fine(tmp_path):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.save(tmp_path / "a.pdf")
    pdf.save(tmp_path / "b.pdf")
    assert restore_palettes(str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")) == (0, 0)
