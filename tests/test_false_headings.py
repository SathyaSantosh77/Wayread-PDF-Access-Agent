import pikepdf
from pikepdf import Array, Dictionary, Name

from pdfaccess.false_headings import demote_false_headings
from pdfaccess.tag_glyphs import tag_glyphs

BODY = "".join(f"/P <</MCID {i}>> BDC BT /F1 10 Tf 72 {600 - 14 * i} Td (Body text line number {i} here.) Tj ET EMC "
               for i in range(12))


def _page(path, pieces, drawing=b"", in_block=False):
    """One tagged page: twelve body paragraphs at 10 pt, then each (kind, content operators) piece as its own tag."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)
    content = BODY
    kinds = ["/P"] * 12
    for kind, operators in pieces:
        content += f"/{kind[1:]} <</MCID {len(kinds)}>> BDC {operators} EMC "
        kinds.append(kind)
    resources = Dictionary(Font=Dictionary(F1=font))
    if in_block:                                           # the tagged text drawn inside a form XObject
        form = pdf.make_stream(content.encode())
        form.Type, form.Subtype, form.BBox = Name.XObject, Name.Form, Array([0, 0, 612, 792])
        form.Resources, form.StructParents = resources, 1
        page.obj.Resources = Dictionary(XObject=Dictionary(X1=form))
        page.obj.Contents = pdf.make_stream(drawing + b" q /X1 Do Q")
    else:
        page.obj.Resources = resources
        page.obj.Contents = pdf.make_stream(drawing + b" " + content.encode())
    page.obj.StructParents = 0
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document))
    elems = []
    for mcid, kind in enumerate(kinds):
        mark = Dictionary(Type=Name.MCR, MCID=mcid, Stm=form, Pg=page.obj) if in_block else mcid
        elems.append(pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name(kind), P=document, Pg=page.obj, K=mark)))
    document.K = Array(elems)
    nums = [0, pdf.make_indirect(Array([] if in_block else elems))] + ([1, pdf.make_indirect(Array(elems))] if in_block else [])
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=document, ParentTree=Dictionary(Nums=Array(nums))))
    document.P = root
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(str(path))
    return str(path)


def _kinds(path):
    with pikepdf.open(path) as pdf:
        return [str(kid.S) for kid in pdf.Root.StructTreeRoot.K.K][12:]


BARS = b"0.5 g 100 200 20 60 re f 140 200 20 90 re f 180 200 20 40 re f 0 G 90 195 m 220 195 l S "


def test_rotated_margin_text_is_not_a_heading(tmp_path):
    path = _page(tmp_path / "a.pdf", [("/H1", "BT /F1 14 Tf 0 1 -1 0 30 300 Tm (arXiv:2506.00001v1 [cs.LG]) Tj ET"),
                                      ("/H1", "BT /F1 20 Tf 72 720 Td (Real title) Tj ET")])
    assert [reason for reason, _ in demote_false_headings(path)] == ["rotated text in the page margin"]
    assert _kinds(path) == ["/P", "/H1"]


def test_a_chart_label_and_a_caption_lose_the_heading_role_but_a_large_heading_keeps_it(tmp_path):
    path = _page(tmp_path / "a.pdf", [("/H2", "BT /F1 9 Tf 123 210 Td (Q1) Tj ET"),
                                      ("/H3", "BT /F1 10 Tf 72 300 Td (Figure 3: Dwellings per 1,000 people) Tj ET"),
                                      ("/H1", "BT /F1 20 Tf 72 720 Td (Key Messages) Tj ET")], drawing=BARS)
    reasons = {reason for reason, _ in demote_false_headings(path)}
    assert reasons == {"words inside a drawing", "a figure or table caption"}
    assert _kinds(path) == ["/P", "/P", "/H1"]


def test_body_size_headings_clear_of_drawings_or_numbered_stay(tmp_path):
    path = _page(tmp_path / "a.pdf", [("/H3", "BT /F1 10 Tf 72 720 Td (Background) Tj ET"),
                                      ("/H4", "BT /F1 10 Tf 100 185 Td (4.2 Results) Tj ET")], drawing=BARS)
    assert demote_false_headings(path) == []
    assert _kinds(path) == ["/H3", "/H4"]


def test_two_labels_far_apart_joined_into_one_heading_are_not_a_heading(tmp_path):
    path = _page(tmp_path / "a.pdf", [("/H4", "BT /F1 7 Tf 72 700 Td (ALL HOUSEHOLDS) Tj 240 0 Td (LOW-INCOME) Tj ET")])
    assert [reason for reason, _ in demote_false_headings(path)] == ["words from separate places on the page"]


def test_demoting_the_first_heading_renumbers_the_rest_so_no_level_is_skipped(tmp_path):
    path = _page(tmp_path / "a.pdf", [("/H1", "BT /F1 14 Tf 0 1 -1 0 30 300 Tm (arXiv:2506.00001v1 [cs.LG]) Tj ET"),
                                      ("/H2", "BT /F1 20 Tf 72 720 Td (Real title) Tj ET")])
    demote_false_headings(path)
    assert _kinds(path) == ["/P", "/H1"]


def test_letters_drawn_inside_a_block_are_found_through_the_block(tmp_path):
    path = _page(tmp_path / "a.pdf", [("/H1", "BT /F1 20 Tf 72 720 Td (Key Messages) Tj ET")], in_block=True)
    found = {"".join(c["text"] for c in chars) for chars in tag_glyphs(path).values()}
    assert "Key Messages" in found and "Body text line number 0 here." in found


def test_an_untagged_file_is_left_alone(tmp_path):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.save(str(tmp_path / "a.pdf"))
    assert demote_false_headings(str(tmp_path / "a.pdf")) == []
