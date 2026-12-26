import pikepdf
import pdfplumber
import pytest

from pdfaccess import table_layer
from pdfaccess.tree import tree_lines

PICTURE = {"page": 1, "x0": 100.0, "top": 100.0, "x1": 400.0, "bottom": 300.0}
DATA = {"type": "table", "title": "Central Dogma",
        "columns": ["Process", "Done by"], "rows": [["DNA Replication", ""], ["Transcription RNA", "polymerase"]],
        "geometry": {"x_lines": [0, 150, 300], "y_lines": [0, 60, 130, 200], "size": (300, 200)}}


def make_pdf(path, rotate=0, parent_tree=True, crop=False):
    """A tagged one-page PDF whose only content is a picture marked as a Figure (MCID 0)."""
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(600, 800))
    image = pdf.make_stream(b"\xff" * 3, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=1, Height=1,
                            ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8)
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image))
    page.obj.Contents = pdf.make_stream(b"/Figure <</MCID 0>> BDC q 300 0 0 200 100 500 cm /Im0 Do Q EMC\n")
    page.obj.StructParents = 0
    if rotate:
        page.obj.Rotate = rotate
    if crop:
        page.obj.CropBox = [10, 10, 500, 700]
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document))
    figure = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=document,
                                                  Pg=page.obj, K=0, Alt=pikepdf.String("Image on page 1. No description available yet.")))
    document.K = pikepdf.Array([figure])
    root = pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=pikepdf.Array([document]))
    if parent_tree:
        root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Array([figure])])))
    document.P = pdf.make_indirect(root)
    pdf.Root.StructTreeRoot = document.P
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.save(path)
    with pikepdf.open(path) as saved:                     # object numbers can change on save: ask the saved file
        figure_id = saved.Root.StructTreeRoot.K[0].K[0].objgen
    return str(path), figure_id


def test_a_real_table_is_added_with_text_in_the_right_place(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    done, why = table_layer.add_table_layer(path, figure, PICTURE, DATA)
    assert done and why is None
    lines = tree_lines(path)
    assert "Table  (page 1)" in lines
    assert sum(line.strip().startswith("TR") for line in lines) == 3
    assert sum(line.strip().startswith("TH") for line in lines) == 4          # 2 column names + 2 row names
    assert any("Text: Transcription RNA" in line for line in lines)
    assert any("(empty)" in line for line in lines)                            # empty cells keep their place
    assert any("Alt: Picture of the table that follows." in line for line in lines)
    assert any(line.strip().startswith("Caption") and "Text: Central Dogma" in line for line in lines)
    with pdfplumber.open(path) as pdf:
        words = {w["text"]: w for w in pdf.pages[0].extract_words()}
    assert {"Process", "Replication", "polymerase"} <= set(words)
    assert 100 <= words["Process"]["x0"] <= 160 and 100 <= words["Process"]["top"] <= 170    # inside its cell
    assert words["polymerase"]["x0"] > words["Transcription"]["x0"] + 100                    # second column is to the right
    assert words["Transcription"]["top"] > words["Process"]["top"]                           # lower row is lower


def test_every_text_has_its_structure_element_in_the_parent_tree(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    table_layer.add_table_layer(path, figure, PICTURE, DATA)
    with pikepdf.open(path) as pdf:
        entries = pdf.Root.StructTreeRoot.ParentTree.Nums[1]
        assert len(entries) == 1 + 1 + 5                               # the picture + the caption + 5 cells that hold text
        assert str(entries[0].S) == "/Figure"
        assert str(entries[1].S) == "/Caption"
        for number, cell in enumerate(entries[1:], start=1):
            assert str(cell.S) in ("/Caption", "/TH", "/TD") and int(cell.K) == number


def test_the_page_looks_the_same_the_added_text_is_invisible(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    table_layer.add_table_layer(path, figure, PICTURE, DATA)
    with pikepdf.open(path) as pdf:
        added = pdf.pages[0].Contents[-1].read_bytes()
    assert b"3 Tr" in added and added.count(b"BDC") == added.count(b"EMC") == 6


@pytest.mark.parametrize("kwargs, reason", [
    ({"parent_tree": False}, "parent tree"),
    ({"rotate": 90}, "rotated"),
    ({"crop": True}, "crop box"),
])
def test_when_a_check_fails_nothing_is_changed_and_the_reason_is_given(tmp_path, kwargs, reason):
    path, figure = make_pdf(tmp_path / "a.pdf", **kwargs)
    before = open(path, "rb").read()
    done, why = table_layer.add_table_layer(path, figure, PICTURE, DATA)
    assert not done and reason in why
    assert open(path, "rb").read() == before


def test_text_the_font_cannot_hold_is_refused(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    before = open(path, "rb").read()
    data = dict(DATA, columns=["Процесс", "Done by"])
    done, why = table_layer.add_table_layer(path, figure, PICTURE, data)
    assert not done and "characters" in why and open(path, "rb").read() == before


def test_a_table_without_positions_is_refused(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    done, why = table_layer.add_table_layer(path, figure, PICTURE, {k: v for k, v in DATA.items() if k != "geometry"})
    assert not done and "positions" in why


def test_brackets_and_backslashes_in_a_cell_do_not_break_the_page(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    data = dict(DATA, rows=[["a (b) \\ c", ""], ["x", "y"]])
    assert table_layer.add_table_layer(path, figure, PICTURE, data)[0]
    with pdfplumber.open(path) as pdf:
        assert "(b)" in pdf.pages[0].extract_text()


def test_without_a_title_there_is_no_caption(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    assert table_layer.add_table_layer(path, figure, PICTURE, dict(DATA, title=""))[0]
    assert not any(line.strip().startswith("Caption") for line in tree_lines(path))


def test_a_run_of_empty_cells_becomes_one_wide_cell_and_the_grid_stays_regular(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    data = {"type": "table", "title": "", "columns": ["A", "B", "C", "D"], "rows": [["x", "", "", ""], ["y", "", "z", ""]],
            "geometry": {"x_lines": [0, 75, 150, 225, 300], "y_lines": [0, 60, 130, 200], "size": (300, 200)}}
    assert table_layer.add_table_layer(path, figure, PICTURE, data)[0]
    with pikepdf.open(path) as pdf:
        table = pdf.Root.StructTreeRoot.K[0].K[1]
        assert str(table.S) == "/Table"
        for tr in table.K:
            total = sum(int(cell.A.ColSpan) if "/A" in cell and "/ColSpan" in cell.A else 1 for cell in tr.K)
            assert total == 4                                         # every row still covers 4 columns
        first = table.K[1].K                                          # row ["x", "", "", ""]: TH + one cell of 3
        assert len(first) == 2 and int(first[1].A.ColSpan) == 3
        second = table.K[2].K                                         # row ["y", "", "z", ""]: TH, TD, TD(z), TD
        assert [str(c.S) for c in second] == ["/TH", "/TD", "/TD", "/TD"]
        assert not any("/ColSpan" in c.get("/A", {}) for c in second)


def test_a_page_that_moves_the_coordinate_system_still_gets_the_table_in_the_right_place(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:    # top-level cm, as many PDF makers write it
        pdf.pages[0].obj.Contents = pdf.make_stream(b"1 0 0 1 0 0 cm 0.5 0 0 0.5 0 0 cm\n" + pdf.pages[0].obj.Contents.read_bytes())
        pdf.save(path)
    done, why = table_layer.add_table_layer(path, figure, PICTURE, DATA)
    assert done and why is None
    with pdfplumber.open(path) as pdf:
        words = {w["text"]: w for w in pdf.pages[0].extract_words()}
    assert 100 <= words["Process"]["x0"] <= 160 and 100 <= words["Process"]["top"] <= 170


def test_the_picture_can_keep_its_own_description(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    done, _ = table_layer.add_table_layer(path, figure, PICTURE, DATA, alt="Bar chart. All values are in the table that follows.")
    assert done
    assert any("Alt: Bar chart. All values are in the table that follows." in line for line in tree_lines(path))


def test_a_description_becomes_one_short_alt_and_a_paragraph_right_after_the_figure(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    text = "AI description. Bars rising. " + "Details about every bar (with brackets). " * 12
    done, why = table_layer.add_description_layer(path, figure, PICTURE, text, "Bar chart: Sales. Details follow.")
    assert (done, why) == (True, None)
    with pikepdf.open(path) as pdf:
        document = pdf.Root.StructTreeRoot.K[0]
        assert [str(kid.S) for kid in document.K] == ["/Figure", "/P"]
        assert str(document.K[0].Alt) == "Bar chart: Sales. Details follow."
        assert pdf.Root.StructTreeRoot.ParentTree.Nums[1][1].objgen == document.K[1].objgen    # MCID 1 is the paragraph
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        words = " ".join(page.extract_text().split())
        assert words == " ".join(text.split())                           # every word, in order, on the page
        assert all(char["bottom"] < page.height - 36 for char in page.chars)     # no line falls off the page


def test_a_description_the_font_cannot_hold_changes_nothing(tmp_path):
    path, figure = make_pdf(tmp_path / "a.pdf")
    before = open(path, "rb").read()
    assert table_layer.add_description_layer(path, figure, PICTURE, "Growth \u2192 up", "x")[0] is False
    assert open(path, "rb").read() == before
