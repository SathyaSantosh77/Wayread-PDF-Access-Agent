"""Node: carry the author's REAL image descriptions over from the original onto the freshly tagged file.

It runs after tag, only for files whose original was "badly" or "partly" tagged (route_after_tag in graph.py).
The tagger builds a brand-new tag tree from the page layout and never reads the old one, so any alt text the
author wrote is lost. This node puts it back:

  1. read_figures(original): every Figure with a REAL description, and where it is drawn on its page
  2. read_figures(new file): every Figure the tagger made, and where it is drawn
  3. match(): pair them by page and position (rectangles that overlap a lot), one to one, never guessing
  4. apply(): write the description onto the new Figure, unless it already has a real one

Where a Figure is drawn is found the same way on both sides: each tag points to "marked content" on its page by
a number (MCID), and pdfplumber reports that number for every picture it finds. The picture rectangles that belong
to a Figure, joined together, are the Figure's rectangle.

This version carries image descriptions only. Heading levels, title and language come later.
"""
import pdfplumber
import pikepdf

from .placeholders import OUR_PLACEHOLDER, is_useless_alt

MIN_OVERLAP = 0.5         


def _mcids(node, page, found):
    """Collect (page_number, mcid) for everything a tag (and its children) points to. `page` is inherited."""
    if isinstance(node, int):                                   # a bare number = an MCID on the current page
        found.append((page, node))
    elif isinstance(node, pikepdf.Array):
        for child in node:
            _mcids(child, page, found)
    elif isinstance(node, pikepdf.Dictionary):
        if "/MCID" in node:                                     # a marked-content reference, maybe on another page
            found.append((node.get("/Pg", page), int(node.MCID)))
        elif "/S" in node:                                      # a child tag
            _mcids(node.get("/K"), node.get("/Pg", page), found)


def _figure_tags(pdf):
    """Every Figure tag in reading order, with the pages and MCIDs it points to. Works on an open pikepdf.Pdf."""
    page_numbers = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}
    figures, seen = [], set()

    def walk(node, page):
        if isinstance(node, pikepdf.Array):
            for child in node:
                walk(child, page)
            return
        if not isinstance(node, pikepdf.Dictionary) or "/S" not in node:
            return
        if node.objgen != (0, 0):
            if node.objgen in seen:
                return
            seen.add(node.objgen)
        page = node.get("/Pg", page)
        if str(node.S) == "/Figure":
            refs = []
            _mcids(node.get("/K"), page, refs)
            marks = {(page_numbers.get(pg.objgen) if isinstance(pg, pikepdf.Dictionary) else None, mcid)
                     for pg, mcid in refs}
            figures.append({"objgen": node.objgen, "alt": str(node.get("/Alt", "")).strip() or None, "marks": marks})
        walk(node.get("/K"), page)

    tree = pdf.Root.get("/StructTreeRoot")
    if tree is not None:
        walk(tree.get("/K"), None)
    return figures


def _picture_boxes(path):
    """{(page_number, mcid): [rectangles]} for every picture pdfplumber finds inside marked content."""
    boxes = {}
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            for image in page.images:
                if image.get("mcid") is not None:
                    box = (image["x0"], image["top"], image["x1"], image["bottom"])
                    boxes.setdefault((number, image["mcid"]), []).append(box)
    return boxes


def _union(rects):
    return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))


def read_figures(path):
    """Every Figure in the file: [{"objgen", "page", "rect", "alt"}]. "page" and "rect" are None when the Figure
    has no picture (for example a drawing made of lines) or its pictures sit on more than one page: then there is
    no single rectangle to compare, and the Figure is never matched."""
    boxes = _picture_boxes(path)
    with pikepdf.open(path) as pdf:
        tags = _figure_tags(pdf)
    figures = []
    for tag in tags:
        pages = {mark[0] for mark in tag["marks"] if mark in boxes}
        page = pages.pop() if len(pages) == 1 else None
        rects = [rect for mark in tag["marks"] if mark[0] == page for rect in boxes.get(mark, [])] if page else []
        figures.append({"objgen": tag["objgen"], "page": page, "rect": _union(rects) if rects else None,
                        "alt": tag["alt"]})
    return figures



def overlap(a, b):
    """Intersection over union of two rectangles (x0, top, x1, bottom): 1.0 = the same, 0.0 = not touching."""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    inter = width * height
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area if area > 0 else 0.0


def has_real_alt(alt):
    """A description worth keeping: not missing, not junk, and not our own placeholder."""
    return bool(alt) and not is_useless_alt(alt) and not OUR_PLACEHOLDER.match(alt)


def match(original, new):
    """Pair each original Figure that has a REAL description with exactly one new Figure on the same page whose
    rectangle overlaps it by at least MIN_OVERLAP. Pairs are made only when the choice is clear: one candidate on
    each side. Returns (pairs, skipped) where pairs = [(original, new)] and skipped = originals left unmatched."""
    sources = [fig for fig in original if has_real_alt(fig["alt"])]
    candidates = {id(src): [fig for fig in new if src["rect"] and fig["rect"] and fig["page"] == src["page"]
                            and overlap(src["rect"], fig["rect"]) >= MIN_OVERLAP] for src in sources}
    claimed = {}                                                # new figure id -> how many sources want it
    for found in candidates.values():
        for fig in found:
            claimed[id(fig)] = claimed.get(id(fig), 0) + 1
    pairs, skipped = [], []
    for src in sources:
        found = candidates[id(src)]
        if len(found) == 1 and claimed[id(found[0])] == 1:
            pairs.append((src, found[0]))
        else:                                                   # no match, or more than one possibility: never guess
            skipped.append(src)
    return pairs, skipped


def apply(path, pairs):
    """Write each original description onto its new Figure, unless the new one already has a real description.
    Changes the file in place. Returns how many descriptions were written."""
    written = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for src, fig in pairs:
            elem = pdf.get_object(fig["objgen"])
            if has_real_alt(str(elem.get("/Alt", "")).strip()):
                continue                                        # never overwrite a real description
            elem.Alt = pikepdf.String(src["alt"])
            written += 1
        if written:
            pdf.save(path)
    return written


def carry_over(state):
    """The node. Reads state["input_path"] (the original, never changed) and changes state["working_pdf"] in place.
    It never raises: on any problem the file stays exactly as tag made it, and the report says so."""
    try:
        original = read_figures(state["input_path"])
        new = read_figures(state["working_pdf"])
        pairs, skipped = match(original, new)
        written = apply(state["working_pdf"], pairs)
    except Exception as error:                                  # a carry-over problem must never stop a run
        return {"notes": [f"Image descriptions from the original could not be carried over ({error})."]}
    real = len(pairs) + len(skipped)                            # every original Figure with a real description
    if not real:
        return {"notes": ["The original had no real image descriptions to carry over."]}
    note = f"Carried over {written} of {real} image descriptions from the original."
    if skipped:
        note += f" {len(skipped)} could not be matched with confidence, so those images keep a placeholder."
    return {"notes": [note]}
