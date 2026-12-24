"""Two fixers for links (veraPDF rules 7.18.1-2, 7.18.5-2 and 7.18.5-1).

  7.18.1-2, 7.18.5-2  A link has no description (/Contents). A screen reader then says only "link". We write the words
                      the link sits on, or, when it sits on no words, where it goes (its web address or its page).
  7.18.5-1            A link is not in the tag tree, so a screen reader never finds it. We add a Link tag for it where
                      the link is in reading order, next to the tagged text it sits on or near.

Both only add entries; the page looks the same.
"""
import re

import pdfplumber
import pikepdf
import pypdfium2


def _links(pdf):
    """(page number, page, link annotation) for every visible link."""
    for number, page in enumerate(pdf.pages):
        for annot in page.obj.get("/Annots", []):
            if annot.get("/Subtype") == "/Link" and not int(annot.get("/F", 0)) & 2:
                yield number, page, annot


def _target(pdf, annot):
    """Where the link goes, in words: its web address, "page N", or another part of the document (a named place)."""
    action = annot.get("/A")
    if action is not None and action.get("/URI") is not None:
        return str(action.URI)
    dest = annot.get("/Dest") or (action.get("/D") if action is not None else None)
    if isinstance(dest, pikepdf.Array) and len(dest):
        for number, page in enumerate(pdf.pages):
            if page.obj.objgen == dest[0].objgen:
                return f"page {number + 1}"
    return "Link to another part of this document" if dest is not None else ""


def add_link_descriptions(path):
    """Give every link without /Contents a description. Returns how many links got one."""
    with pikepdf.open(path) as pdf:
        wanted = [(n, [float(v) for v in a.Rect]) for n, _, a in _links(pdf) if not str(a.get("/Contents", "")).strip()]
    if not wanted:
        return 0
    words, chars = [], {}
    document = pypdfium2.PdfDocument(path)
    try:
        for number, (x0, y0, x1, y1) in wanted:
            if number not in chars:                             # each character of the page with its middle point
                page = document[number].get_textpage()
                chars[number] = [(page.get_text_range(i, 1), page.get_charbox(i)) for i in range(page.count_chars())]
            # only characters whose middle is inside the link, so letters of the lines above and below stay out
            text = "".join(c for c, (left, b, r, t) in chars[number]
                           if min(x0, x1) <= (left + r) / 2 <= max(x0, x1) and min(y0, y1) <= (b + t) / 2 <= max(y0, y1))
            words.append(re.sub(r"\s+", " ", text).strip())
    finally:
        document.close()
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        todo = [a for _, _, a in _links(pdf) if not str(a.get("/Contents", "")).strip()]
        for annot, text in zip(todo, words):
            description = text or _target(pdf, annot)
            if description:
                annot["/Contents"] = pikepdf.String(description)
                fixed += 1
        if fixed:
            pdf.save(path)
    return fixed


def _marked_content(path):
    """{page number: [(mcid, lowest y, highest y, [(x, y) of each character])]} of the tagged text on each page."""
    out = {}
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages):
            pieces = {}
            for char in page.chars:
                if char.get("mcid") is not None:
                    pieces.setdefault(char["mcid"], []).append(((char["x0"] + char["x1"]) / 2, (char["y0"] + char["y1"]) / 2))
            out[number] = [(m, min(y for _, y in p), max(y for _, y in p), p) for m, p in pieces.items()]
    return out


def _place(tree, page, annot, pieces):
    """(tag, index) where the link's tag goes in reading order: right after the tagged text under the link, else
    after the nearest tagged text above it, else before the first one on the page. None when the page has none."""
    x0, y0, x1, y1 = [float(v) for v in annot.Rect]
    left, right, bottom, top = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    under = [m for m, _, _, points in pieces if any(left <= x <= right and bottom <= y <= top for x, y in points)]
    above = sorted((low, m) for m, low, _, _ in pieces if low >= top)
    if under:
        mcid, after = max(under), True
    elif above:
        mcid, after = above[0][1], True
    elif pieces:
        mcid, after = max(pieces, key=lambda p: p[2])[0], False
    else:
        return None
    if "/StructParents" not in page.obj or int(page.obj.StructParents) not in tree:
        return None
    parent = tree[int(page.obj.StructParents)][mcid]
    if str(parent.get("/S")) in ("/Table", "/TR", "/L", "/LI"):
        return None
    if not isinstance(parent.get("/K"), pikepdf.Array):
        parent["/K"] = pikepdf.Array([parent.K])
    for index, kid in enumerate(parent.K):
        if kid == mcid or (isinstance(kid, pikepdf.Dictionary) and kid.get("/MCID") == mcid):
            return parent, index + 1 if after else index
    return None


def tag_untagged_links(path):
    """Give every link that has no tag a Link tag where the link is in reading order (see _place); when that cannot
    be found, at the end of the document's tags. Returns (how many, a note on where they went)."""
    pieces = _marked_content(path)
    placed = {"in place": 0, "at the end": 0}
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            return 0, []
        tree = pikepdf.NumberTree(root.ParentTree)
        kids = root.get("/K")
        document = kids[0] if isinstance(kids, pikepdf.Array) and len(kids) else kids
        if not isinstance(document, pikepdf.Dictionary):
            return 0, []
        key = int(root.get("/ParentTreeNextKey", max([k for k, _ in tree.items()] + [-1]) + 1))
        for number, page, annot in _links(pdf):
            if "/StructParent" in annot and int(annot.StructParent) in tree:
                continue
            spot = _place(tree, page, annot, pieces.get(number, []))
            placed["at the end" if spot is None else "in place"] += 1
            if spot is None:
                if not isinstance(document.get("/K"), pikepdf.Array):
                    document["/K"] = pikepdf.Array([document.K] if "/K" in document else [])
                spot = (document, len(document.K))
            parent, index = spot
            ref = pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=annot, Pg=page.obj)
            if parent.get("/S") == "/Link":                     # the words are already in a Link tag: the link joins it
                element = parent
                parent.K.insert(index, ref)
            else:
                element = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Link,
                                                               P=parent, Pg=page.obj, K=ref))
                parent.K.insert(index, element)
            annot["/StructParent"] = key
            tree[key] = element
            key += 1
        fixed = sum(placed.values())
        if fixed:
            root["/ParentTreeNextKey"] = key
            pdf.save(path)
    note = f"Link tags: {placed['in place']} placed where the link is, {placed['at the end']} at the end of the document."
    return fixed, [note] if placed["at the end"] else []
