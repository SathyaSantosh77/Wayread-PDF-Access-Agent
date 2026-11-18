import io
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont

from pdfaccess import table_grid
from pdfaccess.describe import describe

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")


def font(size=28):
    for name in ("DejaVuSans.ttf", "arial.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    pytest.skip("no TrueType font available")


def table_png(cells, col_width=260, row_height=90, arrow_in=None, lines=True):
    """Draw a ruled table. cells = list of rows of text. arrow_in = (row, col) gets a drawn arrow."""
    rows, cols = len(cells), len(cells[0])
    image = Image.new("RGB", (cols * col_width + 4, rows * row_height + 4), "white")
    draw = ImageDraw.Draw(image)
    if lines:
        for r in range(rows + 1):
            draw.line((1, 1 + r * row_height, cols * col_width + 1, 1 + r * row_height), fill="black", width=3)
        for c in range(cols + 1):
            draw.line((1 + c * col_width, 1, 1 + c * col_width, rows * row_height + 1), fill="black", width=3)
    f = font()
    for r, row in enumerate(cells):
        for c, text in enumerate(row):
            draw.text((20 + c * col_width, 25 + r * row_height), text, fill="black", font=f)
    if arrow_in:
        r, c = arrow_in
        x, y = 200 + c * col_width, 20 + r * row_height
        draw.polygon([(x, y), (x + 30, y), (x + 15, y + 50)], fill="black")      # a filled down-arrow head
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@needs_tesseract
def test_a_ruled_table_is_read_exactly_rows_columns_and_words():
    data, error = table_grid.read_table(table_png([["Process", "Done by", "Start"],
                                                    ["Replication", "", ""],
                                                    ["Translation", "", ""]]))
    assert error is None
    assert data["columns"] == ["Process", "Done by", "Start"]
    assert data["rows"] == [["Replication", "", ""], ["Translation", "", ""]]       # 2 rows, not 5; nothing in "Done by"
    assert "It has 3 columns and 2 rows" in describe(data)


@needs_tesseract
def test_a_drawing_in_a_cell_is_counted_but_not_written_into_the_text():
    data, error = table_grid.read_table(table_png([["Process", "Done by"], ["Replication", ""]], arrow_in=(1, 1)))
    assert error is None
    assert data["rows"][0][0] == "Replication"
    assert data["rows"][0][1] == "" and data["drawings"] == 1
    assert "drawing" not in describe(data)


def test_a_picture_without_a_grid_is_refused_with_a_reason():
    data, error = table_grid.read_table(table_png([["a", "b"], ["c", "d"]], lines=False))
    assert data is None and "no clear grid" in error


def test_a_file_that_is_not_a_picture_is_refused():
    data, error = table_grid.read_table(b"not a png")
    assert data is None and "could not be opened" in error


def test_without_tesseract_the_table_is_refused_not_guessed(monkeypatch):
    monkeypatch.setattr(table_grid, "find_tesseract", lambda: None)
    data, error = table_grid.read_table(table_png([["Process", "Done by"], ["Replication", "x"]]))
    assert data is None and "Tesseract was not found" in error


def test_tesseract_is_found_through_the_setting_when_it_is_not_on_path(monkeypatch, tmp_path):
    fake = tmp_path / "tesseract.exe"
    fake.write_text("")
    monkeypatch.setattr(table_grid.shutil, "which", lambda name: None)
    monkeypatch.setenv("TESSERACT_CMD", str(fake))
    assert table_grid.find_tesseract() == str(fake)
    monkeypatch.setenv("TESSERACT_CMD", str(tmp_path / "missing.exe"))
    for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.delenv(name, raising=False)
    assert table_grid.find_tesseract() is None


def test_line_positions_are_merged_into_one_centre():
    assert table_grid._lines([0, 255, 255, 255, 0, 0, 255, 0]) == [2, 6]
