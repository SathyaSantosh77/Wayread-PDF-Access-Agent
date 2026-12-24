"""Two fixers for links (veraPDF rules 7.18.1-2, 7.18.5-2 and 7.18.5-1).

  7.18.1-2, 7.18.5-2  A link has no description (/Contents). A screen reader then says only "link". We write the words
                      the link sits on, or, when it sits on no words, where it goes (its web address or its page).
  7.18.5-1            A link is not in the tag tree, so a screen reader never finds it. We add a Link tag for it.

Both only add entries; the page looks the same.
"""
import re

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


def tag_untagged_links(path):
    """Put every link that has no tag into a new Link tag at the end of the document's tags. Returns how many."""
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            return 0
        tree = pikepdf.NumberTree(root.ParentTree)
        kids = root.get("/K")
        parent = kids[0] if isinstance(kids, pikepdf.Array) and len(kids) else kids
        if not isinstance(parent, pikepdf.Dictionary):
            return 0
        if not isinstance(parent.get("/K"), pikepdf.Array):
            parent["/K"] = pikepdf.Array([parent.K] if "/K" in parent else [])
        key = int(root.get("/ParentTreeNextKey", max([k for k, _ in tree.items()] + [-1]) + 1))
        for _, page, annot in _links(pdf):
            if "/StructParent" in annot and int(annot.StructParent) in tree:
                continue
            ref = pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=annot, Pg=page.obj)
            element = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Link,
                                                           P=parent, Pg=page.obj, K=ref))
            parent.K.append(element)
            annot["/StructParent"] = key
            tree[key] = element
            key += 1
            fixed += 1
        if fixed:
            root["/ParentTreeNextKey"] = key
            pdf.save(path)
    return fixed
