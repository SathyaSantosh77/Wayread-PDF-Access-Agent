"""The letters each tag holds, with their positions, also for text drawn inside drawing blocks (form XObjects).

pdfplumber gives each letter the marked-content id it sits in, but not whether that id belongs to the page or to a
drawing block: both count from 0. This records which stream each letter was drawn from, then follows the parent tree
(the page's or the block's StructParents) to the tag that owns the letter.
"""
import contextlib

import pdfminer.pdfinterp as interp
import pdfplumber
import pdfplumber.page as plumber_page
import pikepdf


@contextlib.contextmanager
def _streams_recorded():
    """While active, every letter pdfplumber reads carries `stream`: the object number of the drawing block it was
    drawn from, or None for the page's own content."""
    original_do = interp.PDFPageInterpreter.do_Do
    original_tag = plumber_page.PDFPageAggregatorWithMarkedContent.tag_cur_item

    def do_Do(self, xobjid_arg):
        stack = self.device.__dict__.setdefault("_wayread_streams", [])
        try:
            xobj = interp.stream_value(self.xobjmap[interp.literal_name(xobjid_arg)])
            stack.append(getattr(xobj, "objid", None))
        except Exception:
            stack.append(None)
        try:
            return original_do(self, xobjid_arg)
        finally:
            stack.pop()

    def tag_cur_item(self):
        original_tag(self)
        if self.cur_item._objs:
            stack = self.__dict__.get("_wayread_streams") or [None]
            self.cur_item._objs[-1].stream = stack[-1]

    interp.PDFPageInterpreter.do_Do = do_Do
    plumber_page.PDFPageAggregatorWithMarkedContent.tag_cur_item = tag_cur_item
    plumber_page.ALL_ATTRS.add("stream")
    try:
        yield
    finally:
        interp.PDFPageInterpreter.do_Do = original_do
        plumber_page.PDFPageAggregatorWithMarkedContent.tag_cur_item = original_tag
        plumber_page.ALL_ATTRS.discard("stream")


def _owners(pdf):
    """{(page number, stream object number or None): parent-tree list} for pages and their drawing blocks."""
    root = pdf.Root.get("/StructTreeRoot")
    if root is None or "/ParentTree" not in root:
        return {}
    tree = pikepdf.NumberTree(root.ParentTree)

    def entry(key):
        if key is None or int(key) not in tree:
            return None
        found = tree[int(key)]
        return found if isinstance(found, pikepdf.Array) else None

    owners = {}
    for number, page in enumerate(pdf.pages, start=1):
        found = entry(page.obj.get("/StructParents"))
        if found is not None:
            owners[(number, None)] = found
        stack, seen = [page.obj.get("/Resources")], set()
        while stack:
            resources = stack.pop()
            for _, xobject in ((resources or {}).get("/XObject") or {}).items():
                if isinstance(xobject, pikepdf.Stream) and xobject.objgen not in seen:
                    seen.add(xobject.objgen)
                    found = entry(xobject.get("/StructParents"))
                    if found is not None:
                        owners[(number, xobject.objgen[0])] = found
                    stack.append(xobject.get("/Resources"))
    return owners


def tag_glyphs(path):
    """{tag object number: [letter dicts from pdfplumber, each with page_number and its drawing order]} for every tag that holds letters
    directly. A letter in an artifact or in no marked content is left out."""
    found = {}
    with pikepdf.open(path) as pdf:
        owners = _owners(pdf)
        if not owners:
            return found
        with _streams_recorded(), pdfplumber.open(path) as doc:
            for number, page in enumerate(doc.pages, start=1):
                for order, char in enumerate(page.chars):
                    char["order"] = order                      # drawing order on its page
                    mcid = char.get("mcid")
                    if mcid is None:
                        continue
                    table = owners.get((number, char.get("stream")))
                    if table is None or mcid >= len(table) or not isinstance(table[mcid], pikepdf.Dictionary):
                        continue
                    found.setdefault(table[mcid].objgen, []).append(char)
    return found
