"""Tests for the form field fixers. The PDFs are built here, so no sample file is needed."""
import os
import re

import pikepdf

from pdfaccess.fixers.forms import _field_type, split_form_tags, tag_form_fields
from pdfaccess.nodes.form_fields import form_fields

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


def _buttons(tmp_path, words, fields):
    """A page with words [(x, y, text)] and untagged fields [(rect, FT, flags)], each field its own widget;
    a flag of 32768 makes one radio group whose kids are those widgets."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    page.Contents = pdf.make_stream(b" ".join(b"BT /F1 12 Tf %d %d Td (%s) Tj ET" % (x, y, text.encode())
                                              for x, y, text in words))
    widgets, group = [], None
    for i, (rect, kind, flags) in enumerate(fields):
        widget = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget, Rect=rect))
        if flags & 32768:                                          # radio: type, flags and name live on the group
            if group is None:
                group = pdf.make_indirect(pikepdf.Dictionary(FT=pikepdf.Name(kind), Ff=flags, T=pikepdf.String("choice"),
                                                             Kids=pikepdf.Array()))
            group.Kids.append(widget)
            widget.Parent = group
        else:
            widget.FT, widget.Ff, widget.T = pikepdf.Name(kind), flags, pikepdf.String(f"f{i}")
        widgets.append(widget)
    page.Annots = pikepdf.Array(widgets)
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                    K=pikepdf.Array()))
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document,
                                                ParentTree=pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array())),
                                                ParentTreeNextKey=0))
    document.P = root
    pdf.Root.StructTreeRoot = root
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([w for w in widgets if "/Parent" not in w] + ([group] if group else [])))
    path = str(tmp_path / "b.pdf")
    pdf.save(path)
    return path


def _descriptions(path):
    with pikepdf.open(path) as pdf:
        return [str(w.get("/TU", w.get("/Parent", {}).get("/TU", ""))) for w in pdf.pages[0].Annots]


def test_a_check_box_is_named_by_the_words_on_its_right(tmp_path):
    path = _buttons(tmp_path, [(40, 702, "Terms"), (96, 702, "I agree"), (300, 702, "Newsletter")],
                    [([80, 700, 92, 712], "/Btn", 0)])
    tag_form_fields(path)
    assert _descriptions(path) == ["I agree"]                   # not "Terms" on its left, not the far-off word


def test_a_check_box_with_a_label_only_on_its_left_still_gets_it(tmp_path):
    path = _buttons(tmp_path, [(40, 702, "Married")], [([100, 700, 112, 712], "/Btn", 0)])
    tag_form_fields(path)
    assert _descriptions(path) == ["Married"]


def test_a_text_box_still_takes_the_words_on_its_left(tmp_path):
    path = _buttons(tmp_path, [(40, 702, "City"), (260, 702, "Province")], [([80, 698, 250, 714], "/Tx", 0)])
    tag_form_fields(path)
    assert _descriptions(path) == ["City"]


def test_a_radio_group_is_not_named_after_one_of_its_options(tmp_path):
    path = _buttons(tmp_path, [(96, 702, "Yes"), (176, 702, "No")],
                    [([80, 700, 92, 712], "/Btn", 32768), ([160, 700, 172, 712], "/Btn", 32768)])
    fixed, notes = tag_form_fields(path)
    assert _descriptions(path) == ["", ""]
    assert "2 form field(s) have no description" in notes[0]


def test_the_field_type_is_found_on_a_parent_field(tmp_path):
    parent = pikepdf.Dictionary(FT=pikepdf.Name.Btn)
    assert _field_type(pikepdf.Dictionary(Parent=pikepdf.Dictionary(Parent=parent))) == "/Btn"
    assert _field_type(pikepdf.Dictionary()) is None


def _tagged_as_annotation(path):
    """What the tagger does to an untagged file: each field in a Form tag whose Alt, and the widget's Contents,
    say only 'Annotation'."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.StructTreeRoot
        tree = pikepdf.NumberTree(root.ParentTree)
        page = pdf.pages[0]
        for key, widget in enumerate(page.Annots):
            form = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Form, P=root.K,
                                                        Pg=page.obj, Alt=pikepdf.String("Annotation"),
                                                        K=pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=widget, Pg=page.obj)))
            root.K.K.append(form)
            widget.StructParent, widget.Contents = key, pikepdf.String("Annotation")
            tree[key] = form
        root.ParentTreeNextKey = len(page.Annots)
        pdf.save(path)
    return path


def test_a_field_the_tagger_called_annotation_gets_its_real_name_everywhere(tmp_path):
    path = _tagged_as_annotation(_buttons(tmp_path, [(40, 702, "City")], [([80, 698, 250, 714], "/Tx", 0)]))
    assert tag_form_fields(path) == (1, [])
    with pikepdf.open(path) as pdf:
        widget = pdf.pages[0].Annots[0]
        form = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)[int(widget.StructParent)]
        assert str(widget.TU) == "City" and str(form.Alt) == "City" and str(widget.Contents) == "City"
    assert tag_form_fields(path) == (0, [])                     # named once; the next round changes nothing


def test_an_annotation_field_with_no_clear_label_or_in_a_radio_group_is_listed_not_named_after_its_id(tmp_path):
    path = _tagged_as_annotation(_buttons(tmp_path, [(40, 702, "City"), (96, 652, "Yes")],
                                          [([80, 698, 250, 714], "/Tx", 0), ([300, 400, 400, 420], "/Tx", 0),
                                           ([80, 650, 92, 662], "/Btn", 32768)]))
    fixed, notes = tag_form_fields(path)
    assert fixed == 1 and "2 form field(s) have no description" in notes[0]
    assert _descriptions(path) == ["City", "", ""]              # never the field id ("f1", "choice")
    with pikepdf.open(path) as pdf:
        assert str(pdf.pages[0].Annots[1].Contents) == "Annotation"


def test_the_solve_step_leaves_a_file_without_form_fields_untouched(tmp_path):
    path = _buttons(tmp_path, [(40, 702, "Just text")], [])
    before = os.path.getmtime(path), open(path, "rb").read()
    assert form_fields({"working_pdf": path}) == {"notes": []}
    assert (os.path.getmtime(path), open(path, "rb").read()) == before


def test_the_solve_step_names_fields_and_says_so(tmp_path):
    path = _tagged_as_annotation(_buttons(tmp_path, [(40, 702, "City")], [([80, 698, 250, 714], "/Tx", 0)]))
    notes = form_fields({"working_pdf": path})["notes"]
    assert "1 tag(s) or name(s) added" in notes[0] and _descriptions(path) == ["City"]


def test_a_field_with_a_real_description_gets_it_on_its_annotation_tag_too(tmp_path):
    path = _pdf(tmp_path, [([300, 400, 400, 420], 0, "Postal code")])
    _tagged_as_annotation(path)
    assert tag_form_fields(path) == (1, [])
    with pikepdf.open(path) as pdf:
        widget = pdf.pages[0].Annots[0]
        form = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)[int(widget.StructParent)]
        assert str(widget.TU) == "Postal code" and str(form.Alt) == "Postal code"
    assert tag_form_fields(path) == (0, [])


def _with_captions(path, captions):
    """Give each widget a /MK /CA caption (None: no /MK at all)."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for widget, caption in zip(pdf.pages[0].Annots, captions):
            if caption is not None:
                widget.MK = pikepdf.Dictionary(CA=pikepdf.String(caption))
        pdf.save(path)
    return path


def test_a_push_button_is_named_by_its_own_caption(tmp_path):
    path = _with_captions(_pdf(tmp_path, [([300, 400, 360, 420], 65536, None), ([300, 300, 360, 320], 65536, "Print form")]),
                          ["Submit", "Print"])
    tag_form_fields(path)
    with pikepdf.open(path) as pdf:
        assert [str(w.get("/TU", "")) for w in pdf.pages[0].Annots] == ["Submit", "Print form"]   # a TU it had is kept


def test_a_caption_without_two_letters_in_a_row_is_not_a_name(tmp_path):
    fields = [([300, 400 - 40 * i, 360, 420 - 40 * i], 65536, None) for i in range(4)]
    path = _with_captions(_pdf(tmp_path, fields), [">>", "1", "X", None])
    fixed, notes = tag_form_fields(path)
    assert "4 form field(s) have no description" in notes[0]
    with pikepdf.open(path) as pdf:
        assert ["/TU" in w for w in pdf.pages[0].Annots] == [False] * 4


def test_a_check_box_tick_character_is_never_taken_as_its_name(tmp_path):
    path = _with_captions(_buttons(tmp_path, [], [([80, 700, 92, 712], "/Btn", 0)]), ["4"])
    tag_form_fields(path)
    assert _descriptions(path) == [""]


def test_the_animate_names_still_win_over_a_caption(tmp_path):
    path = _with_captions(_pdf(tmp_path, [([300, 400, 315, 415], 65536, None)], names=["0.PlayRight"]), ["|>"])
    tag_form_fields(path)
    with pikepdf.open(path) as pdf:
        assert str(pdf.pages[0].Annots[0].TU) == "Play"


def _marked_form(tmp_path, lines, fields, kind="/P"):
    """A tagged page like the tagger leaves it: each line of words [(x, y, text)] is marked content in its own
    tag (kind), and every field [(name, rect)] has a Form tag at the END of the document."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    page.Contents = pdf.make_stream(b" ".join(b"/P <</MCID %d>> BDC BT /F1 12 Tf %d %d Td (%s) Tj ET EMC"
                                              % (i, x, y, text.encode()) for i, (x, y, text) in enumerate(lines)))
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                    K=pikepdf.Array()))
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document))
    document.P = root
    marks = []
    for i in range(len(lines)):
        tag = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name(kind), P=document,
                                                   Pg=page.obj, K=pikepdf.Array([i])))
        document.K.append(tag)
        marks.append(tag)
    nums, widgets = [0, pikepdf.Array(marks)], []
    for key, (name, rect) in enumerate(fields, 1):
        widget = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget, FT=pikepdf.Name.Tx,
                                                      T=pikepdf.String(name), TU=pikepdf.String(name), Rect=rect,
                                                      StructParent=key))
        form = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Form, P=document,
                                                    Pg=page.obj, K=pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=widget,
                                                                                      Pg=page.obj)))
        document.K.append(form)
        widgets.append(widget)
        nums += [key, form]
    page.Annots = pikepdf.Array(widgets)
    page.StructParents = 0
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array(nums)))
    root.ParentTreeNextKey = len(fields) + 1
    pdf.Root.StructTreeRoot = root
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array(widgets))
    path = str(tmp_path / "m.pdf")
    pdf.save(path)
    return path


def _reading(path):
    """The document's tags in order: the text of each marked line, and [name] for each field."""
    with pikepdf.open(path) as pdf:
        texts = [str(t) for t in re.findall(rb"\((.*?)\) Tj", pdf.pages[0].Contents.read_bytes())]
        out = []

        def walk(node):
            if isinstance(node, pikepdf.Array):
                for kid in node:
                    walk(kid)
            elif isinstance(node, int):
                out.append(texts[int(node)][2:-1])
            elif isinstance(node, pikepdf.Dictionary):
                if node.get("/Type") == "/OBJR":
                    out.append(f"[{node.Obj.T}]")
                elif "/S" in node:
                    walk(node.get("/K"))
        walk(pdf.Root.StructTreeRoot.K)
        return out


LINES = [(72, 740, "Registration"), (72, 700, "Name:"), (96, 660, "I agree"), (72, 620, "Campus:")]
FIELDS = [("campus", [140, 615, 300, 632]), ("agree", [80, 658, 92, 670]), ("name", [140, 695, 300, 712]),
          ("submit", [72, 560, 140, 580])]


def test_form_tags_the_tagger_left_at_the_end_move_after_their_labels(tmp_path):
    path = _marked_form(tmp_path, LINES, FIELDS)
    fixed, notes = tag_form_fields(path)
    assert _reading(path) == ["Registration", "Name:", "[name]", "I agree", "[agree]", "Campus:", "[campus]", "[submit]"]
    assert fixed == 4 and "Moved 4 form field(s)" in notes[0]
    assert tag_form_fields(path) == (0, [])                     # a second run changes and says nothing


def test_fields_after_the_same_words_go_left_to_right(tmp_path):
    path = _marked_form(tmp_path, [(72, 700, "Seat?"), (96, 660, "Yes"), (176, 660, "No")],
                        [("no", [160, 658, 172, 670]), ("yes", [80, 658, 92, 670])])
    tag_form_fields(path)
    assert _reading(path) == ["Seat?", "Yes", "No", "[yes]", "[no]"]


def test_a_field_whose_words_are_in_a_table_cell_stays_where_it_is(tmp_path):
    path = _marked_form(tmp_path, [(72, 700, "Amount")], [("amount", [140, 695, 300, 712])], kind="/TD")
    assert tag_form_fields(path) == (0, [])
    assert _reading(path) == ["Amount", "[amount]"]             # still at the end, not inside the cell


def test_a_form_tagged_by_hand_keeps_its_order(tmp_path):
    path = _marked_form(tmp_path, LINES, FIELDS)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:    # every field inside a paragraph, none loose
        document = pdf.Root.StructTreeRoot.K
        holder = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=document,
                                                      K=pikepdf.Array([k for k in document.K if k.S == "/Form"])))
        for form in holder.K:
            form.P = holder
        document.K = pikepdf.Array([k for k in document.K if k.S != "/Form"] + [holder])
        pdf.save(path)
    before = _reading(path)
    assert tag_form_fields(path) == (0, [])
    assert _reading(path) == before
