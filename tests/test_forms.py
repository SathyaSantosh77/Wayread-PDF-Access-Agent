"""Tests for the form field fixers. The PDFs are built here, so no sample file is needed."""
import pikepdf

from pdfaccess.fixers.forms import split_form_tags, tag_form_fields

TEXT = b"BT /F1 12 Tf 72 700 Td (Last name) Tj ET /P <</MCID 0>> BDC BT /F1 12 Tf 72 650 Td (Spouse) Tj ET EMC"


def _pdf(tmp_path, fields, shared_form=False, names=None):
    """fields: (rect, flags, TU or None). With shared_form, every field and the word "Spouse" sit in one Form tag."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    page.Contents = pdf.make_stream(TEXT)
    widgets = []
    for rect, flags, tu in fields:
        widget = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget,
                                                      FT=pikepdf.Name.Tx, T=pikepdf.String(names[len(widgets)] if names else f"f{len(widgets)}"),
                                                      Ff=flags, Rect=rect))
        if tu:
            widget.TU = pikepdf.String(tu)
        widgets.append(widget)
    page.Annots = pikepdf.Array(widgets)
    page.StructParents = 0
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                    K=pikepdf.Array()))
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document))
    document.P = root
    nums = [0, pikepdf.Array([document])]
    if shared_form:
        form = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Form, P=document,
                                                    Pg=page.obj, K=pikepdf.Array([0])))
        nums[1] = pikepdf.Array([form])
        for key, widget in enumerate(widgets, 1):
            form.K.append(pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=widget, Pg=page.obj))
            widget.StructParent = key
            nums += [key, form]
        document.K.append(form)
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=nums))
    root.ParentTreeNextKey = len(widgets) + 1
    pdf.Root.StructTreeRoot = root
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array(widgets))
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def test_a_form_tag_holding_two_fields_and_text_becomes_one_tag_per_field(tmp_path):
    path = _pdf(tmp_path, [([200, 690, 400, 710], 0, "Last name"), ([200, 640, 400, 660], 0, "Spouse")],
                shared_form=True)
    assert split_form_tags(path) == 1
    with pikepdf.open(path) as pdf:
        document = pdf.Root.StructTreeRoot.K
        kinds = [str(kid.get("/Type")) if "/S" not in kid else str(kid.S) for kid in document.K]
        assert kinds == ["/MCR", "/Form", "/Form"]               # the text first, then one Form tag per field
        tree = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)
        assert tree[0][0].objgen == document.objgen              # the text now belongs to the tag around it
        for form, widget in zip(list(document.K)[1:], pdf.pages[0].Annots):
            assert form.K.Obj.objgen == widget.objgen
            assert tree[int(widget.StructParent)].objgen == form.objgen
    assert split_form_tags(path) == 0


def test_an_untagged_field_gets_a_form_tag_and_the_label_beside_it(tmp_path):
    path = _pdf(tmp_path, [([140, 695, 300, 712], 0, None)])
    assert tag_form_fields(path) == (2, [])                     # one tag added, one description added
    with pikepdf.open(path) as pdf:
        widget = pdf.pages[0].Annots[0]
        assert str(widget.TU) == "Last name"
        form = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)[int(widget.StructParent)]
        assert form.S == "/Form" and form.K.Obj.objgen == widget.objgen
    assert tag_form_fields(path) == (0, [])


def test_a_field_with_no_clear_label_or_a_push_button_is_listed_not_guessed(tmp_path):
    path = _pdf(tmp_path, [([300, 400, 400, 420], 0, None), ([140, 695, 300, 712], 65536, None),
                           ([140, 645, 300, 662], 0, "Partner")])
    fixed, notes = tag_form_fields(path)
    assert fixed == 3 and "2 form field(s) have no description" in notes[0] and "pages 1" in notes[0]
    with pikepdf.open(path) as pdf:
        assert ["/TU" in w for w in pdf.pages[0].Annots] == [False, False, True]
        assert str(pdf.pages[0].Annots[2].TU) == "Partner"         # a description it already had is kept


def test_animation_buttons_get_words_only_for_their_exact_names(tmp_path):
    names = ["0.PlayRight", "1.StepLeft", "anm0", "0.3", "0.Rewind", "PlayRight"]
    path = _pdf(tmp_path, [([300 + 20 * i, 400, 315 + 20 * i, 415], 65536, None) for i in range(6)], names=names)
    fixed, notes = tag_form_fields(path)
    with pikepdf.open(path) as pdf:
        assert [str(w.get("/TU", "")) for w in pdf.pages[0].Annots] == [
            "Play", "Step back one frame", "Animation 1", "Animation 1", "", ""]
    assert "2 form field(s) have no description" in notes[0]
