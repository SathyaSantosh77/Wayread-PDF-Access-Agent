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

It also carries heading levels (4b): a heading in the original whose visible text matches exactly one tag on the
same page of the new file gives that tag its level (H1..H6). Levels are applied in reading order and never allowed
to skip a level (H1 then H3), because PDF/UA forbids that.
"""
import re

import pdfplumber
import pikepdf

from .metadata import _title_is_missing, is_valid_lang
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
    """Every Figure in the file: [{"objgen", "page", "rect", "alt", "marked"}]. "page" and "rect" are None when the
    Figure has no picture (for example a drawing made of lines) or its pictures sit on more than one page: then there
    is no single rectangle to compare, and the Figure is never matched. "marked" is False when the Figure points to no
    content at all, so nothing is known about what it holds."""
    boxes = _picture_boxes(path)
    with pikepdf.open(path) as pdf:
        tags = _figure_tags(pdf)
    figures = []
    for tag in tags:
        pages = {mark[0] for mark in tag["marks"] if mark in boxes}
        page = pages.pop() if len(pages) == 1 else None
        rects = [rect for mark in tag["marks"] if mark[0] == page for rect in boxes.get(mark, [])] if page else []
        figures.append({"objgen": tag["objgen"], "page": page, "rect": _union(rects) if rects else None,
                        "alt": tag["alt"], "marked": bool(tag["marks"])})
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


# ---------------------------------------------------------------- heading levels (4b)

HEADING = re.compile(r"^/H([1-6])$")
TEXT_KINDS = {"/P", "/H", "/H1", "/H2", "/H3", "/H4", "/H5", "/H6"}     # tags that may receive a heading level


def _norm(text):
    """Text for comparing: lower case, one space between words."""
    return " ".join(str(text).lower().split())


def _texts(path):
    """{(page_number, mcid): text} from the characters pdfplumber finds inside marked content."""
    pieces = {}
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            for char in page.chars:
                if char.get("mcid") is not None:
                    pieces.setdefault((number, char["mcid"]), []).append(char["text"])
    return {key: "".join(chars) for key, chars in pieces.items()}


def _text_tags(pdf):
    """Every tag in reading order: {"objgen", "kind" (role map resolved), "page", "marks"}. "marks" are the
    (page_number, mcid) pairs of the tag AND everything below it, so a heading's text includes its children."""
    page_numbers = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}
    tree = pdf.Root.get("/StructTreeRoot")
    role_map = tree.get("/RoleMap", {}) if tree is not None else {}
    tags, seen = [], set()

    def resolve(kind):
        for _ in range(10):                                    # follow the role map (custom name -> standard name)
            if kind not in role_map:
                break
            kind = str(role_map[kind])
        return kind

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
        refs = []
        _mcids(node.get("/K"), page, refs)
        marks = [(page_numbers.get(pg.objgen) if isinstance(pg, pikepdf.Dictionary) else None, mcid) for pg, mcid in refs]
        actual = str(node.ActualText) if "/ActualText" in node else None
        tags.append({"objgen": node.objgen, "kind": resolve(str(node.S)), "marks": marks, "actual": actual})
        walk(node.get("/K"), page)

    if tree is not None:
        walk(tree.get("/K"), None)
    return tags

def read_headings(path):
    """Every heading in reading order: [{"level", "text", "page", "top"}]. A heading's ActualText is its text when it
    holds the same letters (it only adds the spaces between words). Letters are found through the tag that owns them,
    so letters of a drawing block that shares marked-content numbers with the page are never mixed in."""
    from ..tag_glyphs import tag_glyphs
    glyphs = tag_glyphs(path)
    headings = []
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as plumber:
        tags = [tag for tag in _text_tags(pdf) if re.fullmatch(r"/H\d?", tag["kind"]) and tag["marks"]]
        for tag in tags:
            chars = sorted(_tag_letters(pdf.get_object(tag["objgen"]), glyphs, set()),
                           key=lambda c: (c["page_number"], c["order"])) or _page_letters(tag, plumber)
            pages = {c["page_number"] for c in chars}
            if len(pages) != 1:
                continue
            page_number = pages.pop()
            text = " ".join("".join(c["text"] for c in chars).split())
            if text and tag["actual"] and " ".join(tag["actual"].split()).replace(" ", "") == text.replace(" ", ""):
                text = " ".join(tag["actual"].split())       # the same letters with the spaces the page leaves out
            if not text:
                continue
            top = min(char["top"] for char in chars)
            level = int(tag["kind"][2]) if len(tag["kind"]) > 2 else 1
            headings.append({"level": level, "text": text, "page": page_number, "top": top})
    return headings


def _page_letters(tag, plumber):
    """For a file with no parent tree: the letters of the tag's marked content, matched by page and number."""
    pages = {mark[0] for mark in tag["marks"]}
    if len(pages) != 1 or None in pages:
        return []
    page_number = pages.pop()
    mcids = {mark[1] for mark in tag["marks"] if mark[0] == page_number}
    return [char for char in plumber.pages[page_number - 1].chars if char.get("mcid") in mcids]


def _tag_letters(node, glyphs, seen):
    """The letters of a tag and of every tag inside it."""
    if node.objgen in seen:
        return []
    seen.add(node.objgen)
    out = list(glyphs.get(node.objgen, []))
    kids = node.get("/K")
    for kid in (list(kids) if isinstance(kids, pikepdf.Array) else [kids]):
        if isinstance(kid, pikepdf.Dictionary) and "/S" in kid:
            out += _tag_letters(kid, glyphs, seen)
    return out


def read_text_tags(path):
    """Tags that hold text, with their page and normalised text: [{"objgen", "kind", "page", "text"}].
    A tag whose text sits on more than one page gets page None and is never matched."""
    texts = _texts(path)
    with pikepdf.open(path) as pdf:
        tags = _text_tags(pdf)
    found = []
    for tag in tags:
        if tag["kind"] not in TEXT_KINDS:
            continue
        marks = [mark for mark in tag["marks"] if mark in texts]
        pages = {mark[0] for mark in marks}
        text = _norm("".join(texts[mark] for mark in marks))
        if text:
            found.append({"objgen": tag["objgen"], "kind": tag["kind"],
                          "page": pages.pop() if len(pages) == 1 else None, "text": text})
    return found


def match_headings(original, new):
    """Pair each numbered heading (H1..H6) in the original with the ONE tag in the new file that has the same page
    and exactly the same text. Two candidates, or two original headings with the same text, means skip."""
    headings = [tag for tag in original if HEADING.match(tag["kind"]) and tag["page"]]
    keys = [(h["page"], h["text"]) for h in headings]
    pairs, skipped = [], []
    for heading in headings:
        key = (heading["page"], heading["text"])
        found = [tag for tag in new if (tag["page"], tag["text"]) == key]
        if len(found) == 1 and keys.count(key) == 1:
            pairs.append((heading, found[0]))
        else:
            skipped.append(heading)
    return pairs, skipped


def apply_headings(path, pairs, new_tags):
    """Give matched tags the original level, in reading order, never skipping a level: a heading may be at most one
    level deeper than the heading before it. Returns (changed, promoted, too_deep):
    changed = levels written, promoted = of those, paragraphs that became headings, too_deep = skipped for the order."""
    wanted = {fig["objgen"]: int(HEADING.match(heading["kind"]).group(1)) for heading, fig in pairs}
    changed = promoted = too_deep = 0
    previous = 0                                               # level of the last heading so far (0 = none yet)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for tag in new_tags:                                   # reading order of the new file
            current = HEADING.match(tag["kind"])
            level = wanted.get(tag["objgen"])
            if level is not None:
                if level > previous + 1:                       # would skip a level: keep the tag as the tagger made it
                    too_deep += 1
                elif not current or int(current.group(1)) != level:
                    pdf.get_object(tag["objgen"]).S = pikepdf.Name(f"/H{level}")
                    changed += 1
                    promoted += tag["kind"] == "/P"
                    previous = level
                    continue
            if current:
                previous = int(current.group(1))
        if changed:
            pdf.save(path)
    return changed, promoted, too_deep


def carry_over(state):
    """The node. Reads state["input_path"] (the original, never changed) and changes state["working_pdf"] in place.
    It never raises: on any problem the file stays exactly as tag made it, and the report says so."""
    return {"notes": [_carry_descriptions(state), _carry_headings(state), _carry_title_and_language(state)]}


def _carry_descriptions(state):
    """4a: image descriptions. Returns one note."""
    try:
        original = read_figures(state["input_path"])
        new = read_figures(state["working_pdf"])
        pairs, skipped = match(original, new)
        written = apply(state["working_pdf"], pairs)
    except Exception as error:                                  # a carry-over problem must never stop a run
        return f"Image descriptions from the original could not be carried over ({error})."
    real = len(pairs) + len(skipped)                            # every original Figure with a real description
    if not real:
        return "The original had no real image descriptions to carry over."
    note = f"Carried over {written} of {real} image descriptions from the original."
    if skipped:
        note += f" {len(skipped)} could not be matched with confidence, so those images keep a placeholder."
    return note


def _carry_headings(state):
    """4b: heading levels. Returns one note."""
    try:
        original = read_text_tags(state["input_path"])
        new = read_text_tags(state["working_pdf"])
        pairs, skipped = match_headings(original, new)
        with pikepdf.open(state["working_pdf"]) as pdf:
            order = [{"objgen": tag["objgen"], "kind": tag["kind"]} for tag in _text_tags(pdf) if tag["kind"] in TEXT_KINDS]
        changed, promoted, too_deep = apply_headings(state["working_pdf"], pairs, order)
    except Exception as error:                                  # never stop a run
        return f"Heading levels from the original could not be carried over ({error})."
    total = len(pairs) + len(skipped)
    if not total:
        return "The original had no numbered headings to carry over."
    same = len(pairs) - changed - too_deep                      # matched, and the new tag already had that level
    note = f"Carried over the heading level of {changed + same} of {total} headings"
    if promoted:
        note += f" ({promoted} paragraph{'s' if promoted != 1 else ''} became a heading)"
    note += "."
    if skipped or too_deep:
        note += (f" {len(skipped) + too_deep} skipped (no confident match, or the level would skip one,"
                 " which PDF/UA does not allow).")
    return note


# ---------------------------------------------------------------- title and language (4c)

def carry_title_and_language(original_path, new_path):
    """Copy the original's /Lang and title onto the new file, but only where the new file has none and the
    original's value is real (a valid language tag; a title that is not empty, generic or a file name).
    Never overwrites anything. Returns a list of what was copied, e.g. ["language (en)", "title"]."""
    with pikepdf.open(original_path) as pdf:
        lang = str(pdf.Root.get("/Lang", "")).strip()
        title = str(pdf.docinfo.get("/Title", "")).strip()
    copied = []
    with pikepdf.open(new_path, allow_overwriting_input=True) as pdf:
        if is_valid_lang(lang) and not is_valid_lang(str(pdf.Root.get("/Lang", "")).strip()):
            pdf.Root.Lang = pikepdf.String(lang)
            copied.append(f"language ({lang})")
        if not _title_is_missing(title) and _title_is_missing(str(pdf.docinfo.get("/Title", "")).strip()):
            pdf.docinfo["/Title"] = pikepdf.String(title)
            copied.append("title")
        if copied:
            pdf.save(new_path)
    return copied


def _carry_title_and_language(state):
    """4c: title and language. Returns one note."""
    try:
        copied = carry_title_and_language(state["input_path"], state["working_pdf"])
    except Exception as error:                                  # never stop a run
        return f"The original's title and language could not be carried over ({error})."
    if not copied:
        return "Title and language: nothing to carry over (the new file already has them, or the original had none)."
    return "Kept the original's " + " and ".join(copied) + "."
