import pdfplumber
import pikepdf
from pikepdf import Array, Dictionary, Name

from pdfaccess.inline_forms import inline_tagged_forms
from pdfaccess.review_checks import tag_texts


def _form_page(path, opacity=1.0, page_key=0, form_key=1, drawn_twice=False):
    """One page whose heading and paragraph are drawn inside a form block, tagged through /Stm references."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)
    form = pdf.make_stream(b"/GS1 gs /H1 <</MCID 0>> BDC BT /F1 20 Tf 72 700 Td (Annual report) Tj ET EMC "
                           b"/P <</MCID 1>> BDC BT /F1 11 Tf 72 660 Td (Some words here.) Tj ET EMC")
    form.Type, form.Subtype, form.BBox = Name.XObject, Name.Form, Array([0, 0, 612, 792])
    form.Resources = Dictionary(Font=Dictionary(F1=font), ExtGState=Dictionary(GS1=Dictionary(ca=opacity)))
    form.StructParents = form_key
    page.obj.Resources = Dictionary(XObject=Dictionary(X1=form))
    page.obj.Contents = pdf.make_stream(b"q /X1 Do Q" + (b" q /X1 Do Q" if drawn_twice else b""))
    page.obj.StructParents = page_key
    heading = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.H1, Pg=page.obj,
                                           K=Dictionary(Type=Name.MCR, MCID=0, Stm=form, Pg=page.obj)))
    para = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, Pg=page.obj,
                                        K=Dictionary(Type=Name.MCR, MCID=1, Stm=form, Pg=page.obj)))
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, K=Array([heading, para])))
    heading.P = para.P = document
    nums = [form_key, pdf.make_indirect(Array([heading, para]))]
    if page_key != form_key:
        nums = [page_key, pdf.make_indirect(Array([]))] + nums if page_key < form_key else nums + [page_key, Array([])]
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=document, ParentTree=Dictionary(Nums=Array(nums)),
                                        ParentTreeNextKey=max(page_key, form_key) + 1))
    document.P = root
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(str(path))
    return str(path)


def _references_into_blocks(path):
    with pikepdf.open(path) as pdf:
        kids = [obj.K for obj in pdf.objects if isinstance(obj, pikepdf.Dictionary) and obj.get("/Type") == "/StructElem"]
        return sum(1 for kid in kids if isinstance(kid, pikepdf.Dictionary) and "/Stm" in kid)


def _words(path):
    with pdfplumber.open(path) as pdf:
        return pdf.pages[0].extract_text()


def test_tagged_text_in_a_form_block_moves_into_the_page_with_its_tags(tmp_path):
    path = _form_page(tmp_path / "a.pdf")
    before = _words(path)
    assert inline_tagged_forms(path) == 1
    assert _references_into_blocks(path) == 0
    assert _words(path) == before
    assert [(kind, text) for kind, _, _, text in tag_texts(path)] == [("/H1", "Annual report"), ("/P", "Some words here.")]
    with pikepdf.open(path) as pdf:
        assert "/X1" not in pdf.pages[0].Resources.XObject
        owners = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)[int(pdf.pages[0].StructParents)]
        assert [str(o.S) for o in owners] == ["/H1", "/P"]


def test_a_page_sharing_its_number_with_the_block_gets_its_own(tmp_path):
    path = _form_page(tmp_path / "a.pdf", page_key=1, form_key=1)
    assert inline_tagged_forms(path) == 1
    assert [(kind, text) for kind, _, _, text in tag_texts(path)] == [("/H1", "Annual report"), ("/P", "Some words here.")]


def test_see_through_or_reused_blocks_stay_where_they_are(tmp_path):
    see_through = _form_page(tmp_path / "a.pdf", opacity=0.5)
    assert inline_tagged_forms(see_through) == 0
    assert _references_into_blocks(see_through) == 2
    reused = _form_page(tmp_path / "b.pdf", drawn_twice=True)
    assert inline_tagged_forms(reused) == 0


def test_an_untagged_file_is_left_alone(tmp_path):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.save(tmp_path / "a.pdf")
    assert inline_tagged_forms(str(tmp_path / "a.pdf")) == 0
