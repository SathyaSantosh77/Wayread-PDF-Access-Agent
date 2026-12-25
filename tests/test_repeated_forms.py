import pikepdf

from pdfaccess.fixers.repeated_forms import copy_repeated_forms


def _pdf(tmp_path, tagged):
    """Two pages that both draw one block holding a tagged mark. tagged=False: the mark belongs to no tag."""
    pdf = pikepdf.new()
    block = pdf.make_stream(b"/P <</MCID 0>> BDC BT /F1 9 Tf (Header) Tj ET EMC",
                            Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form, BBox=[0, 0, 200, 50],
                            StructParents=5)
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=pikepdf.Array()))
    nums = []
    for number in range(2):
        pdf.add_blank_page()
        page = pdf.pages[number]
        page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=block))
        page.obj.Contents = pdf.make_stream(b"/P <</MCID 0>> BDC EMC /Fm0 Do")
        page.obj.StructParents = number
        body = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc,
                                                    K=pikepdf.Array([0]), Pg=page.obj))
        doc.K.append(body)
        nums += [number, pikepdf.Array([body])]
    if tagged:
        header = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc,
                                                      Pg=pdf.pages[0].obj))
        header.K = pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.MCR, MCID=0, Stm=block)])
        doc.K.insert(1, header)
        nums += [5, pikepdf.Array([header])]
    pdf.Root.StructTreeRoot = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.StructTreeRoot, K=doc, ParentTree=pikepdf.Dictionary(Nums=pikepdf.Array(nums)),
        ParentTreeNextKey=6))
    path = str(tmp_path / "a.pdf")
    pdf.save(path)
    return path


def test_the_second_placement_gets_its_own_copy_and_tag_after_that_pages_text(tmp_path):
    path = _pdf(tmp_path, tagged=True)
    assert copy_repeated_forms(path) == 1
    with pikepdf.open(path) as pdf:
        first, second = (page.obj.Resources.XObject.Fm0 for page in pdf.pages)
        assert first.objgen != second.objgen and int(second.StructParents) == 6
        kids = list(pdf.Root.StructTreeRoot.K.K)
        assert len(kids) == 4 and kids[3].K[0].Stm.objgen == second.objgen      # page 2's text, then its header
    assert copy_repeated_forms(path) == 0


def test_marks_that_belong_to_no_tag_become_artifacts(tmp_path):
    path = _pdf(tmp_path, tagged=False)
    assert copy_repeated_forms(path) == 1
    with pikepdf.open(path) as pdf:
        block = pdf.pages[0].obj.Resources.XObject.Fm0
        assert block.read_bytes().startswith(b"/Artifact BMC") and "/StructParents" not in block
