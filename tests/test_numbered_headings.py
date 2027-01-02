import pikepdf
from pikepdf import Array, Dictionary, Name

from pdfaccess.numbered_headings import promote_numbered_sections
from pdfaccess.review_checks import tag_texts


def _paper(path, item_font="F2", item_text="Are the features the same?", heading=True, items=1):
    """A page with a numbered H4 "3.1. Features" in bold, a paragraph, and a list whose item is "4.1." + item_text."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    regular = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)
    bold = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name("/Helvetica-Bold"))
    page.obj.Resources = Dictionary(Font=Dictionary(F1=regular, F2=bold))
    ops = (b"/H4 <</MCID 0>> BDC BT /F2 9 Tf 72 700 Td (3.1. Features) Tj ET EMC "
           b"/P <</MCID 1>> BDC BT /F1 9 Tf 72 680 Td (Some body words.) Tj ET EMC ")
    mcid = 2
    for n in range(items):
        y = 640 - 20 * n
        ops += (f"/Lbl <</MCID {mcid}>> BDC BT /{item_font} 9 Tf 72 {y} Td (4.{n + 1}.) Tj ET EMC "
                f"/LBody <</MCID {mcid + 1}>> BDC BT /{item_font} 9 Tf 90 {y} Td ({item_text}) Tj ET EMC ").encode()
        mcid += 2
    page.obj.Contents = pdf.make_stream(ops)
    page.obj.StructParents = 0
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document))

    def elem(kind, k, parent):
        return pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name(kind), P=parent, Pg=page.obj, K=k))

    h = elem("/H4" if heading else "/P", 0, document)
    p = elem("/P", 1, document)
    lst = elem("/L", Array([]), document)
    owners = [h, p]
    for n in range(items):
        li = elem("/LI", Array([]), lst)
        lbl, body = elem("/Lbl", 2 + 2 * n, li), elem("/LBody", 3 + 2 * n, li)
        li.K = Array([lbl, body])
        lst.K.append(li)
        owners += [lbl, body]
    document.K = Array([h, p, lst])
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=document,
                                        ParentTree=Dictionary(Nums=Array([0, pdf.make_indirect(Array(owners))]))))
    document.P = root
    pdf.Root.StructTreeRoot = root
    pdf.save(str(path))
    return str(path)


def _headings(path):
    return [(kind, text) for kind, _, _, text in tag_texts(path) if kind.startswith("/H")]


def test_a_one_item_list_that_is_a_numbered_section_becomes_a_heading_at_its_siblings_level(tmp_path):
    path = _paper(tmp_path / "a.pdf")
    assert promote_numbered_sections(path) == ["4.1.Arethefeaturesthesame?"]      # letters only, no spaces
    # the same level as "3.1. Features"; both become H1 because no level above them exists in this small file
    assert _headings(path) == [("/H1", "3.1. Features"), ("/H1", "4.1.Are the features the same?")]
    with pikepdf.open(path) as pdf:
        owners = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)[0]
        assert [str(o.S) for o in owners] == ["/H1", "/P", "/H1", "/H1"]


def test_nothing_changes_without_firm_evidence(tmp_path):
    no_heading = _paper(tmp_path / "a.pdf", heading=False)             # no numbered heading to compare with
    other_font = _paper(tmp_path / "b.pdf", item_font="F1")            # the item is not in the headings' font
    two_items = _paper(tmp_path / "c.pdf", items=2)                    # a real list of two numbered items
    lower_case = _paper(tmp_path / "d.pdf", item_text="and the rest")  # no capital after the number
    for path in (no_heading, other_font, two_items, lower_case):
        assert promote_numbered_sections(path) == []


def test_an_untagged_file_is_left_alone(tmp_path):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.save(str(tmp_path / "a.pdf"))
    assert promote_numbered_sections(str(tmp_path / "a.pdf")) == []
