"""Two fixers for form fields (veraPDF rules 7.18.4-2, 7.18.4-1 and 7.18.1-3).

  7.18.4-2  A Form tag holds more than its one field (other fields, or the field's printed text). A screen reader then
            announces them as one thing. We give every field its own Form tag and move the rest next to it.
  7.18.4-1  A visible field is not in a Form tag, so a screen reader never finds it. We add one where the field is in
  7.18.1-3  reading order (the same placing as links), and give a field with no description (TU) the label printed just
            left of it or just above it, only when that label is clear. A field with no clear label is listed instead.

Only tags and descriptions change; the page and the fields themselves stay as they were.
"""
import re

import pdfplumber
import pikepdf

from .links import _marked_content, _place

GAP = 30                                                       # a label this close (points) counts as the field's label
WORD_GAP = 12                                                  # words of one label are closer than this (points)
# The buttons the LaTeX animate package draws under an animation are icons with fixed names such as "0.PlayRight"
# (animation 0). Only these exact names get words; any other button with no description is listed for a person.
ANIMATE_BUTTONS = {"EndLeft": "Go to first frame", "StepLeft": "Step back one frame", "PlayLeft": "Play backwards",
                   "PlayPauseLeft": "Play backwards or pause", "PlayRight": "Play", "PlayPauseRight": "Play or pause",
                   "StepRight": "Step forward one frame", "EndRight": "Go to last frame", "Minus": "Slower",
                   "Reset": "Default speed", "Plus": "Faster"}
ANIMATE_NAME = re.compile(r"(\d+)\.(\w+)$|anm(\d+)$")


def _animate_word(name):
    """Words for an animate button or frame by its exact field name, else None."""
    found = ANIMATE_NAME.fullmatch(name)
    if found is None:
        return None
    if found.group(3) is not None or found.group(2).isdigit():   # "anm0" or "0.12": the animation itself
        return f"Animation {int(found.group(1) or found.group(3)) + 1}"
    return ANIMATE_BUTTONS.get(found.group(2))


def _kids(element):
    kids = element.get("/K")
    return list(kids) if isinstance(kids, pikepdf.Array) else [] if kids is None else [kids]


def _is_objr(kid):
    return isinstance(kid, pikepdf.Dictionary) and kid.get("/Type") == "/OBJR"


def _has_role(element):
    attributes = element.get("/A")
    attributes = list(attributes) if isinstance(attributes, pikepdf.Array) else [attributes]
    return any(isinstance(a, pikepdf.Dictionary) and "/Role" in a for a in attributes)


def split_form_tags(path):
    """Give every field its own Form tag: a Form tag without a Role may hold only its one field. Its other contents
    (more fields, the field's printed text) move to the tag around it, just before it. Returns how many were split."""
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            return 0
        tree = pikepdf.NumberTree(root.ParentTree)
        role_map = root.get("/RoleMap", {})
        todo, seen = [root], set()
        while todo:
            element = todo.pop()
            for kid in _kids(element):
                if isinstance(kid, pikepdf.Dictionary) and "/S" in kid and kid.objgen not in seen:
                    seen.add(kid.objgen)
                    todo.append(kid)
            name = str(element.get("/S"))
            kids, parent = _kids(element), element.get("/P")
            fields = [kid for kid in kids if _is_objr(kid)]
            if (str(role_map.get(name, name)) != "/Form" or _has_role(element) or not fields
                    or kids == fields[:1] or not isinstance(parent, pikepdf.Dictionary)):
                continue
            moved = []
            for kid in kids:
                if _is_objr(kid):
                    continue
                if isinstance(kid, int) or (isinstance(kid, pikepdf.Dictionary) and "/MCID" in kid):
                    page = kid.get("/Pg", element.get("/Pg")) if isinstance(kid, pikepdf.Dictionary) else element.get("/Pg")
                    mcid = int(kid) if isinstance(kid, int) else int(kid.MCID)
                    if page is None or "/StructParents" not in page:
                        break                                   # cannot tell which page it is on: leave this tag alone
                    numbers = tree[int(page.StructParents)]
                    if mcid < len(numbers):
                        numbers[mcid] = parent
                    moved.append(pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=page, MCID=mcid))
                else:
                    kid["/P"] = parent                          # a tag inside the Form tag
                    moved.append(kid)
            else:
                forms = [element]
                element["/K"] = fields[0]
                for field in fields[1:]:                        # one more Form tag for each further field
                    form = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=element.S, P=parent,
                                                                K=field))
                    if "/Pg" in field:
                        form["/Pg"] = field.Pg
                    if "/StructParent" in field.Obj:
                        tree[int(field.Obj.StructParent)] = form
                    forms.append(form)
                siblings = _kids(parent)
                at = next(i for i, kid in enumerate(siblings) if isinstance(kid, pikepdf.Dictionary) and kid.objgen == element.objgen)
                parent["/K"] = pikepdf.Array(siblings[:at] + moved + forms + siblings[at + 1:])
                fixed += 1
        if fixed:
            pdf.save(path)
    return fixed


def _label(page, rect, right_first=False):
    """The words printed just left of the field on its line, else the line just above it, when clear; else None.
    A check box is labelled on its right ("[x] I agree"), so with right_first the words just right of it come first."""
    x0, y0, x1, y1 = rect
    height = page.height
    top, bottom = height - y1, height - y0                      # pdfplumber measures from the top
    words = page.extract_words()
    if right_first:
        right = sorted((w for w in words if w["x0"] >= x1 - 1
                        and abs((w["top"] + w["bottom"]) / 2 - (top + bottom) / 2) < (bottom - top) / 2 + 2),
                       key=lambda w: w["x0"])
        if right and right[0]["x0"] - x1 < GAP:
            run = [right[0]]
            for word in right[1:]:                              # stop at a wide gap: the next field's label
                if word["x0"] - run[-1]["x1"] > WORD_GAP:
                    break
                run.append(word)
            return " ".join(w["text"] for w in run).strip(" :")
    left = [w for w in words if w["x1"] <= x0 and x0 - w["x1"] < GAP + 200
            and abs((w["top"] + w["bottom"]) / 2 - (top + bottom) / 2) < (bottom - top) / 2 + 2]
    if left:
        line = sorted(left, key=lambda w: w["x0"])
        if x0 - line[-1]["x1"] < GAP:
            return " ".join(w["text"] for w in line).strip(" :")
    above = [w for w in words if 0 <= top - w["bottom"] < GAP / 2 and w["x0"] < x1 and w["x1"] > x0]
    return " ".join(w["text"] for w in sorted(above, key=lambda w: w["x0"])).strip(" :") or None


def _field_type(field):
    """/Tx, /Btn, /Ch or /Sig, from the field or the nearest parent that has it; None when no level says."""
    while isinstance(field, pikepdf.Dictionary):
        if "/FT" in field:
            return str(field.FT)
        field = field.get("/Parent")
    return None


def _caption(annot):
    """The words printed on a push button (its /MK /CA caption, e.g. "Submit"), when they hold two letters in a row
    (so not ">>", "1" or "X"); else None. Only for push buttons: on a check box /CA is the tick character."""
    look = annot.get("/MK")
    caption = str(look.get("/CA", "")).strip() if isinstance(look, pikepdf.Dictionary) else ""
    return caption if re.search(r"[^\W\d_]{2}", caption) else None


def _name(field, annot, tag, words):
    """Give the field its description (TU), and put the same words in place of the tagger's "Annotation" on its
    Form tag (Alt) and widget (Contents), so a screen reader says the real name wherever it looks."""
    field["/TU"] = pikepdf.String(words)
    if tag is not None and "/Alt" in tag:
        tag["/Alt"] = pikepdf.String(words)
    if str(annot.get("/Contents", "")).strip().lower() == "annotation":
        annot["/Contents"] = pikepdf.String(words)


def _anchor(rect, pieces):
    """The mcid of the nearest tagged text on the field's line or above it: text whose letters reach above the field's
    bottom edge, the lowest of those; at the same height the last one drawn (highest mcid). None when there is none.
    (The heights are the middles of the letters, so a label beside a box sits inside the box's height.)"""
    bottom = min(rect[1], rect[3])
    candidates = [(round(low), -mcid) for mcid, low, high, _ in pieces if high >= bottom]
    return -min(candidates)[1] if candidates else None


def _in_list_or_table(tag):
    for _ in range(50):                                        # walk up to the root
        if not isinstance(tag, pikepdf.Dictionary) or "/S" not in tag:
            return False
        if str(tag.S) in ("/Table", "/TR", "/TH", "/TD", "/L", "/LI", "/Lbl", "/LBody"):
            return True
        tag = tag.get("/P")
    return False


def _reading_order(tree, pieces, placed):
    """Put each field's Form tag right after the tagged text it follows on the page (see _anchor), so Tab visits the
    fields in the order they appear; fields after the same text go top to bottom, then left to right. The tagger
    puts Form tags at the end of the document, so Tab otherwise jumps around. A tag whose text is in a table or
    list, a Link or Form, or on a page with no tagged text, stays where it is. Only files where some Form tag sits
    loose under the document (the tagger's sign) are touched: hand-tagged forms keep their order. Returns how many
    tags moved."""
    grouping = ("/Document", "/Part", "/Sect", "/Div", "/StructTreeRoot")
    if not any(str(form.get("/P", {}).get("/S", form.get("/P", {}).get("/Type"))) in grouping for *_, form in placed):
        return 0                                                # no field left loose: tagged by hand, keep its order
    groups = {}
    for number, page, annot, form in placed:
        rect = [float(v) for v in annot.Rect]
        mcid = _anchor(rect, pieces.get(number, []))
        if mcid is None or "/StructParents" not in page.obj or int(page.obj.StructParents) not in tree:
            continue
        numbers = tree[int(page.obj.StructParents)]
        parent = numbers[mcid] if isinstance(numbers, pikepdf.Array) and mcid < len(numbers) else None
        if not isinstance(parent, pikepdf.Dictionary) or str(parent.get("/S")) in ("/Link", "/Form") or _in_list_or_table(parent):
            continue
        order = (-max(rect[1], rect[3]), min(rect[0], rect[2]))   # top to bottom, then left to right
        groups.setdefault((parent.objgen, mcid), (parent, mcid, []))[2].append((order, form))
    moved = 0
    for parent, mcid, forms in groups.values():
        wanted = [form for _, form in sorted(forms, key=lambda f: f[0])]
        kids = _kids(parent)
        at = next((i for i, kid in enumerate(kids) if kid == mcid or (isinstance(kid, pikepdf.Dictionary)
                                                                       and kid.get("/MCID") == mcid)), None)
        if at is None:
            continue
        after = [kid.objgen for kid in kids[at + 1:at + 1 + len(wanted)] if isinstance(kid, pikepdf.Dictionary)]
        if after == [form.objgen for form in wanted]:
            continue                                            # already in place
        for form in wanted:                                     # take each out of where the tagger put it
            old = form.get("/P")
            if isinstance(old, pikepdf.Dictionary):
                old["/K"] = pikepdf.Array([kid for kid in _kids(old)
                                           if not (isinstance(kid, pikepdf.Dictionary) and kid.objgen == form.objgen)])
        kids = _kids(parent)
        at = next(i for i, kid in enumerate(kids) if kid == mcid or (isinstance(kid, pikepdf.Dictionary)
                                                                      and kid.get("/MCID") == mcid))
        parent["/K"] = pikepdf.Array(kids[:at + 1] + wanted + kids[at + 1:])
        for form in wanted:
            form["/P"] = parent
        moved += len(wanted)
    return moved


def tag_form_fields(path):
    """Give each visible field that has no Form tag one, in reading order, and a description (TU) from its clear label
    when it has none. Returns (how many fields changed, notes for the log)."""
    pieces = _marked_content(path)
    tagged, named, unnamed, placed = 0, 0, [], []             # placed: (page index, page, widget, its Form tag)
    plumber = pdfplumber.open(path)                             # for the printed labels; closed before saving
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            plumber.close()
            return 0, []
        tree = pikepdf.NumberTree(root.ParentTree)
        kids = root.get("/K")
        document = kids[0] if isinstance(kids, pikepdf.Array) and len(kids) else kids
        known = {k for k, _ in tree.items()}
        key = int(root.get("/ParentTreeNextKey", max(known | {-1}) + 1))
        for number, page in enumerate(pdf.pages):
            for annot in page.obj.get("/Annots", []):
                if annot.get("/Subtype") != "/Widget" or int(annot.get("/F", 0)) & 2:
                    continue                                    # not a field, or hidden
                field = annot if "/T" in annot else annot.get("/Parent", annot)
                tag = tree[int(annot.StructParent)] if int(annot.get("/StructParent", -1)) in known else None
                alt = str(tag.get("/Alt", "")).strip() if tag is not None else ""
                tu = str(field.get("/TU", "")).strip()
                if alt.lower() == "annotation":                 # the tagger's stand-in on untagged files: no description
                    alt = ""
                    if tu:                                      # the field has real words: put them on its tag too
                        _name(field, annot, tag, tu)
                        named += 1
                described = tu or alt
                field_type = _field_type(annot)
                ff = int(field.get("/Ff", 0))
                pushbutton = ff & 65536                                  # its label is drawn on the button itself
                checkbox = field_type == "/Btn" and not ff & 65536 and not ff & 32768
                radio = field_type == "/Btn" and bool(ff & 32768)
                if not described and pushbutton:
                    word = _animate_word(str(field.get("/T", ""))) or _caption(annot)
                    if word:
                        _name(field, annot, tag, word)
                        named += 1
                    else:
                        unnamed.append(number + 1)
                elif not described and radio:                   # the word beside one button names that option, not
                    unnamed.append(number + 1)                  # the question all the buttons share, so a person says
                elif not described:                             # never replaces a description the field already has
                    label = _label(plumber.pages[number], [float(v) for v in annot.Rect], right_first=checkbox)
                    if label:
                        _name(field, annot, tag, label)
                        named += 1
                    else:
                        unnamed.append(number + 1)
                if tag is not None:
                    placed.append((number, page, annot, tag))
                    continue                                    # already tagged
                spot = _place(tree, page, annot, pieces.get(number, []))
                if spot is None or str(spot[0].get("/S")) in ("/Link", "/Form"):
                    if not isinstance(document.get("/K"), pikepdf.Array):
                        document["/K"] = pikepdf.Array([document.K] if "/K" in document else [])
                    spot = (document, len(document.K))
                parent, index = spot
                form = pdf.make_indirect(pikepdf.Dictionary(
                    Type=pikepdf.Name.StructElem, S=pikepdf.Name.Form, P=parent, Pg=page.obj,
                    K=pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=annot, Pg=page.obj)))
                parent.K.insert(index, form)
                annot["/StructParent"] = key
                tree[key] = form
                key += 1
                tagged += 1
                placed.append((number, page, annot, form))
        plumber.close()
        moved = _reading_order(tree, pieces, placed)
        if tagged or named or moved:
            root["/ParentTreeNextKey"] = key
            pdf.save(path)
    notes = [f"Moved {moved} form field(s) to their place in reading order, so Tab visits them as they appear."] if moved else []
    if unnamed and (tagged or named):                          # said once, in the round that changed something
        pages = ", ".join(str(p) for p in sorted(set(unnamed)))
        notes.append(f"{len(unnamed)} form field(s) have no description and no clear label next to them (pages {pages}); "
                     "a person needs to say what each is for.")
    return tagged + named + moved, notes
