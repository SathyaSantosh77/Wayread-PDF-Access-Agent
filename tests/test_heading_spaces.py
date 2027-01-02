import pikepdf
from pikepdf import Array, Dictionary, Name

from pdfaccess.heading_spaces import add_heading_spaces


def _page(path, operators, kind="/H1", extra=None):
    """One page with one tag of the given kind holding the given text operators."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    page.obj.Resources = Dictionary(Font=Dictionary(F1=Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                                                   BaseFont=Name.Helvetica)))
    page.obj.Contents = pdf.make_stream(f"/{kind[1:]} <</MCID 0>> BDC BT /F1 20 Tf 72 700 Td {operators} ET EMC".encode())
    page.obj.StructParents = 0
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document))
    heading = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name(kind), P=document, Pg=page.obj, K=0,
                                           **(extra or {})))
    document.K = Array([heading])
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=document,
                                        ParentTree=Dictionary(Nums=Array([0, pdf.make_indirect(Array([heading]))]))))
    document.P = root
    pdf.Root.StructTreeRoot = root
    pdf.save(str(path))
    return str(path)


def _actual(path):
    with pikepdf.open(path) as pdf:
        value = pdf.Root.StructTreeRoot.K.K[0].get("/ActualText")
        return None if value is None else str(value)


def test_words_placed_by_a_gap_get_their_space(tmp_path):
    path = _page(tmp_path / "a.pdf", "[(T) 82 (rigonometry:) -435 (Bea) 27 (rings)] TJ")
    assert add_heading_spaces(path) == ["Trigonometry: Bearings"]
    assert _actual(path) == "Trigonometry: Bearings"


def test_words_on_two_lines_are_parted_too(tmp_path):
    path = _page(tmp_path / "a.pdf", "(Energy Poverty and) Tj 0 -24 Td (Household Energy) Tj")
    assert add_heading_spaces(path) == ["Energy Poverty and Household Energy"]     # no space where the line breaks
    path = _page(tmp_path / "b.pdf", "(Energy) Tj 0 -24 Td (Vulnerability) Tj")
    assert add_heading_spaces(path) == ["Energy Vulnerability"]


def test_kerning_inside_a_word_adds_no_space(tmp_path):
    path = _page(tmp_path / "a.pdf", "[(W) 80 (ave) 30 (length)] TJ")
    assert add_heading_spaces(path) == []
    assert _actual(path) is None


def test_other_tags_and_headings_with_their_own_text_are_left_alone(tmp_path):
    paragraph = _page(tmp_path / "a.pdf", "[(Key) -400 (Messages)] TJ", kind="/P")
    described = _page(tmp_path / "b.pdf", "[(Key) -400 (Messages)] TJ", extra={"ActualText": pikepdf.String("Key messages")})
    assert add_heading_spaces(paragraph) == [] and add_heading_spaces(described) == []
    assert _actual(described) == "Key messages"


def test_turned_or_spread_out_letters_are_left_alone(tmp_path):
    turned = _page(tmp_path / "a.pdf", "0 1 -1 0 30 300 Tm (Form) Tj")
    spread = _page(tmp_path / "b.pdf", "[(P) -300 (O) -300 (R) -300 (T) -300 (E)] TJ")
    assert add_heading_spaces(turned) == [] and add_heading_spaces(spread) == []


def test_an_untagged_file_is_left_alone(tmp_path):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.save(str(tmp_path / "a.pdf"))
    assert add_heading_spaces(str(tmp_path / "a.pdf")) == []


def test_bookmarks_take_the_spaced_heading_text(tmp_path):
    from pdfaccess.nodes.bookmarks import bookmarks
    path = _page(tmp_path / "a.pdf", "[(T) 82 (rigonometry:) -435 (Bea) 27 (rings)] TJ")
    add_heading_spaces(path)
    bookmarks({"working_pdf": path})
    with pikepdf.open(path) as pdf, pdf.open_outline() as outline:
        assert [item.title for item in outline.root] == ["Trigonometry: Bearings"]


def test_an_actual_text_with_other_letters_is_not_used_for_bookmarks(tmp_path):
    from pdfaccess.nodes.carry_over import read_headings
    path = _page(tmp_path / "a.pdf", "[(Key) -400 (Messages)] TJ", extra={"ActualText": pikepdf.String("Summary")})
    assert [h["text"] for h in read_headings(path)] == ["KeyMessages"]


def test_a_headings_text_leaves_out_a_block_that_reuses_its_marked_content_number(tmp_path):
    from pdfaccess.nodes.carry_over import read_headings
    path = _page(tmp_path / "a.pdf", "(Key Messages) Tj")
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:        # a side stamp drawn in a block, also MCID 0
        page = pdf.pages[0]
        stamp = pdf.make_stream(b"/P <</MCID 0>> BDC BT /F1 8 Tf 20 100 Td (Public Disclosure) Tj ET EMC")
        stamp.Type, stamp.Subtype, stamp.BBox = Name.XObject, Name.Form, Array([0, 0, 612, 792])
        stamp.Resources, stamp.StructParents = page.Resources, 1
        page.Resources.XObject = Dictionary(X1=stamp)
        page.Contents = pdf.make_stream(page.Contents.read_bytes() + b" q /X1 Do Q")
        document = pdf.Root.StructTreeRoot.K
        para = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P, P=document, Pg=page.obj,
                                            K=Dictionary(Type=Name.MCR, MCID=0, Stm=stamp, Pg=page.obj)))
        document.K.append(para)
        pdf.Root.StructTreeRoot.ParentTree.Nums.extend([1, pdf.make_indirect(Array([para]))])
        pdf.save(path)
    assert [h["text"] for h in read_headings(path)] == ["Key Messages"]
