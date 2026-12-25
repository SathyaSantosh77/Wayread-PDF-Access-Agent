"""Tests for giving a Figure tag to real pictures that have none (W488). The PDFs are built here."""
import pikepdf
import pypdfium2

from pdfaccess.fixers.untagged_pictures import tag_untagged_pictures


def _pdf(tmp_path, drawing, block=None):
    """A tagged page: one paragraph (MCID 0) at the top, then `drawing`. /Im1 is a 4x4 grey picture."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    image = pdf.make_stream(bytes([128]) * 16, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=4,
                            Height=4, ColorSpace=pikepdf.Name.DeviceGray, BitsPerComponent=8)
    page.Resources = pikepdf.Dictionary(
        Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                                      BaseFont=pikepdf.Name.Helvetica)),
        XObject=pikepdf.Dictionary(Im1=image))
    if block is not None:                                      # /Fm1: a drawing block that draws /Im1 inside it
        page.Resources.XObject.Fm1 = pdf.make_stream(block, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form,
                                                     BBox=[0, 0, 300, 200], Resources=pikepdf.Dictionary(
                                                         XObject=pikepdf.Dictionary(Im1=image)))
    page.Contents = pdf.make_stream(b"/P <</MCID 0>> BDC BT /F1 12 Tf 72 700 Td (A chart follows) Tj ET EMC " + drawing)
    paragraph = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, Pg=page.obj,
                                                     K=pikepdf.Array([0])))
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                    K=pikepdf.Array([paragraph])))
    paragraph.P = document
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document, ParentTreeNextKey=1,
                                                ParentTree=pdf.make_indirect(pikepdf.Dictionary(
                                                    Nums=[0, pdf.make_indirect(pikepdf.Array([paragraph]))]))))
    document.P = root
    page.obj.StructParents = 0
    pdf.Root.StructTreeRoot = root
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def _picture(path):
    return pypdfium2.PdfDocument(path)[0].render(scale=1).to_pil().tobytes()


def test_a_chart_marked_as_decoration_gets_a_figure_tag_after_the_text_above_it(tmp_path):
    path = _pdf(tmp_path, b"/Artifact BMC q 300 0 0 200 72 400 cm /Im1 Do Q EMC")
    before = _picture(path)
    tagged, notes = tag_untagged_pictures(path)
    assert tagged == 1 and notes == ["Gave a Figure tag to 1 picture that had none."]
    assert _picture(path) == before                            # the page looks the same
    with pikepdf.open(path) as pdf:
        paragraph, figure = pdf.Root.StructTreeRoot.K.K
        assert str(figure.S) == "/Figure" and int(figure.K) == 1
        assert str(figure.Alt) == "Image on page 1. No description available yet."
        assert pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)[0][1] == figure
        drawing = [str(op) for _, op in pikepdf.parse_content_stream(pdf.pages[0])]
        assert drawing[-10:] == ["BMC", "q", "cm", "EMC", "BDC", "Do", "EMC", "BMC", "Q", "EMC"]   # Artifact closed around it
        commands = pikepdf.unparse_content_stream(pikepdf.parse_content_stream(pdf.pages[0])).decode()
        assert "/Artifact BMC" in commands and "/Figure <<" in commands and "/MCID 1" in commands


def test_a_bullet_sized_picture_stays_a_decoration(tmp_path):
    path = _pdf(tmp_path, b"/Artifact BMC q 10 0 0 10 72 400 cm /Im1 Do Q EMC")
    assert tag_untagged_pictures(path) == (0, [])


def test_a_picture_that_covers_the_page_stays_a_background(tmp_path):
    path = _pdf(tmp_path, b"/Artifact BMC q 612 0 0 792 0 0 cm /Im1 Do Q EMC")
    assert tag_untagged_pictures(path) == (0, [])


def test_a_picture_that_already_has_a_tag_is_left_alone(tmp_path):
    path = _pdf(tmp_path, b"/Figure <</MCID 1>> BDC q 300 0 0 200 72 400 cm /Im1 Do Q EMC")
    assert tag_untagged_pictures(path) == (0, [])


def test_a_chart_inside_a_drawing_block_gets_one_figure_for_the_whole_block(tmp_path):
    path = _pdf(tmp_path, b"q 1 0 0 1 72 400 cm /Fm1 Do Q", block=b"q 300 0 0 200 0 0 cm /Im1 Do Q")
    before = _picture(path)
    assert tag_untagged_pictures(path)[0] == 1
    assert _picture(path) == before
    with pikepdf.open(path) as pdf:
        drawing = [(str(op), [str(o) for o in operands]) for operands, op in pikepdf.parse_content_stream(pdf.pages[0])]
    at = drawing.index(("Do", ["/Fm1"]))
    assert drawing[at - 1][0] == "BDC" and drawing[at - 1][1][0] == "/Figure" and drawing[at + 1][0] == "EMC"


def test_a_drawing_block_with_its_own_tags_or_artifacts_is_left_alone(tmp_path):
    for inside in (b"/Figure <</MCID 5>> BDC", b"/Artifact BMC"):
        path = _pdf(tmp_path, b"q 1 0 0 1 72 400 cm /Fm1 Do Q", block=inside + b" q 300 0 0 200 0 0 cm /Im1 Do Q EMC")
        tagged, notes = tag_untagged_pictures(path)
        assert tagged == 0 and "1 reused drawing block(s)" in notes[0]
