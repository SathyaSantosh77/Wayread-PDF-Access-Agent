import pikepdf
from pikepdf import Array, Dictionary, Name

from pdfaccess.fixers.untagged_artifacts import mark_untagged_as_artifacts


def make_pdf(path, content):
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)
    pdf.pages[0].obj.Resources = Dictionary(Font=Dictionary(F1=font))
    pdf.pages[0].obj.Contents = pikepdf.Stream(pdf, content)
    tag = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, Pg=pdf.pages[0].obj, K=0))
    pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=Array([tag])))
    pdf.save(str(path))
    return str(path)


def ops(path):
    with pikepdf.open(path) as pdf:
        return [str(op) for _, op in pikepdf.parse_content_stream(pdf.pages[0])]


def test_a_box_drawn_outside_any_mark_becomes_an_artifact_and_tagged_text_is_untouched(tmp_path):
    # a grey box behind a code example (untagged), then the tagged text on it
    path = make_pdf(tmp_path / "a.pdf", b"0.9 g 50 600 300 40 re f /P <</MCID 0>> BDC BT /F1 12 Tf 60 615 Td (code) Tj ET EMC")
    assert mark_untagged_as_artifacts(path) == 1
    assert ops(path) == ["g", "BMC", "re", "f", "EMC", "BDC", "BT", "Tf", "Td", "Tj", "ET", "EMC"]
    assert mark_untagged_as_artifacts(path) == 0                     # nothing left to do the second time


def test_a_clip_is_left_alone_and_an_untagged_file_is_not_changed(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", b"q 0 0 100 100 re W n Q")
    assert mark_untagged_as_artifacts(path) == 0
    path = make_pdf(tmp_path / "b.pdf", b"50 600 300 40 re f")             # a box, but the file has no tags at all
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        del pdf.Root["/StructTreeRoot"]
        pdf.save(path)
    assert mark_untagged_as_artifacts(path) == 0


def test_tag_types_pdf_1_7_does_not_know_get_a_role_map_entry(tmp_path):
    from pdfaccess.fixers.small_fixes import map_unknown_tag_types
    path = make_pdf(tmp_path / "a.pdf", b"")
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:          # Chrome writes PDF 2.0's /Strong
        tree = pdf.Root.StructTreeRoot
        tree.K = Array([*tree.K, pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name("/Strong"))),
                        pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name("/Callout")))])
        pdf.save(path)
    assert map_unknown_tag_types(path) == 2
    with pikepdf.open(path) as pdf:
        assert dict(pdf.Root.StructTreeRoot.RoleMap) == {"/Callout": Name.Div, "/Strong": Name.Span}
    assert map_unknown_tag_types(path) == 0


def test_a_list_item_with_loose_tags_gets_one_body_around_them(tmp_path):
    from pdfaccess.fixers.small_fixes import wrap_list_item_bodies
    path = make_pdf(tmp_path / "a.pdf", b"")
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:          # Chrome: LI -> Lbl, Strong, NonStruct
        kids = [pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name(kind))) for kind in ("/Lbl", "/Strong", "/NonStruct")]
        item = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.LI, K=Array(kids)))
        pdf.Root.StructTreeRoot.K = Array([pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.L, K=Array([item])))])
        pdf.save(path)
    assert wrap_list_item_bodies(path) == 1
    with pikepdf.open(path) as pdf:
        item = pdf.Root.StructTreeRoot.K[0].K[0]
        assert [str(kid.S) for kid in item.K] == ["/Lbl", "/LBody"]
        assert [str(kid.S) for kid in item.K[1].K] == ["/Strong", "/NonStruct"]
    assert wrap_list_item_bodies(path) == 0
