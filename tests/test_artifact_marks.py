import pikepdf

from pdfaccess.fixers.artifact_marks import lift_tagged_out_of_artifacts


def _pdf(tmp_path, content, block=None):
    """One page with a P tag for MCID 0 of the page. block: content of a drawing block /Fm0 with its own tag."""
    pdf = pikepdf.new()
    pdf.add_blank_page()
    page = pdf.pages[0]
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=pikepdf.Array()))
    text = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, K=0, Pg=page.obj))
    doc.K.append(text)
    nums = [0, pikepdf.Array([text])]
    if block is not None:
        form = pdf.make_stream(block, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form, BBox=[0, 0, 100, 100],
                               StructParents=1)
        figure = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, P=doc,
                                                      Alt="A chart", Pg=page.obj))
        figure.K = pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.MCR, MCID=0, Stm=form)])
        doc.K.append(figure)
        nums += [1, pikepdf.Array([figure])]
        page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form))
    page.obj.Contents = pdf.make_stream(content)
    page.obj.StructParents = 0
    pdf.Root.StructTreeRoot = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.StructTreeRoot, K=doc, ParentTree=pikepdf.Dictionary(Nums=pikepdf.Array(nums))))
    path = str(tmp_path / "a.pdf")
    pdf.save(path)
    return path


def _ops(path):
    with pikepdf.open(path) as pdf:
        return [str(op) for _, op in pikepdf.parse_content_stream(pdf.pages[0])]


def test_tagged_text_inside_an_artifact_comes_out_and_the_artifact_goes_on_after_it(tmp_path):
    path = _pdf(tmp_path, b"/Artifact BMC 0 0 m 5 5 l S /P <</MCID 0>> BDC BT ET EMC 1 1 m S EMC")
    assert lift_tagged_out_of_artifacts(path) == 1
    assert _ops(path) == ["BMC", "m", "l", "S", "EMC", "BDC", "BT", "ET", "EMC", "BMC", "m", "S", "EMC"]


def test_a_tagged_drawing_block_inside_an_artifact_comes_out_and_keeps_its_own_drawing_an_artifact(tmp_path):
    path = _pdf(tmp_path, b"/Artifact BMC /Fm0 Do EMC", block=b"0 0 m 9 9 l S /Figure <</MCID 0>> BDC EMC")
    assert lift_tagged_out_of_artifacts(path) == 2
    assert _ops(path) == ["BMC", "EMC", "Do", "BMC", "EMC"]
    with pikepdf.open(path) as pdf:
        inside = [str(op) for _, op in pikepdf.parse_content_stream(pdf.pages[0].obj.Resources.XObject.Fm0)]
    assert inside == ["BMC", "m", "l", "S", "EMC", "BDC", "EMC", "BMC", "EMC"]


def test_marks_that_belong_to_no_tag_stay_in_the_artifact(tmp_path):
    path = _pdf(tmp_path, b"/Artifact BMC /P <</MCID 5>> BDC BT ET EMC EMC")
    assert lift_tagged_out_of_artifacts(path) == 0
