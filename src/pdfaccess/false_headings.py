"""Take the heading role off text the automatic tagger made a heading by mistake.

The tagger decides what is a heading from how text looks. Two kinds of text fool it, and both are easy to measure
from where the letters sit on the page:

* Rotated text in the page margin, such as the arXiv identifier printed up the side of a preprint's first page:
  most of its letters are turned, and the whole line lies in the outer band of the page.
* A figure or table caption ("Figure 3: ...", "Table 2. ...") no larger than the body text: it names a picture or
  table, it does not start a section.
* Words inside a drawing or a table: chart labels, legend entries, table column names. They are no larger than the
  page's body text, and sit inside a table the page draws, or among several drawn shapes (bars, lines, boxes), or
  are two labels far apart on one line that the tagger joined.

A real heading is either larger than the body text, or stands clear of drawings; those are never touched. Such a tag
becomes a paragraph (P); nothing is guessed and no text changes. Only run this on tags the tagger wrote, never on an
author's own tags.
"""
import re
import statistics

import pdfplumber
import pikepdf

from .fixers.headings import fix_heading_levels
from .tag_glyphs import tag_glyphs

HEADING = re.compile(r"^/H[1-6]?$")
MARGIN = 0.12            # outer band of the page, as a share of its width or height
NEAR = 3                 # how far to look for drawn shapes, in multiples of the heading's letter size
SHAPES = 2               # drawn shapes near the words that make them part of a drawing
NUMBERED = re.compile(r"^\s*\d+(\.\d+)*\.?\s*[A-Z]")      # "4.2 Results": a numbered section keeps its heading
CAPTION = re.compile(r"^\s*(figure|fig\.|table|chart|graph|map|exhibit)\s*[A-Z]?\d+[.:\s]", re.IGNORECASE)
SPREAD = 6               # a gap this many letter sizes wide on one line parts two separate labels
FRAME = 0.5              # a table covering this share of the page is a layout frame
LARGE = 0.3              # a shape covering this share of the page is a background or frame, not part of a drawing


def _headings(pdf):
    found, seen = [], set()
    stack = [pdf.Root.StructTreeRoot.get("/K")]
    while stack:
        node = stack.pop()
        if isinstance(node, pikepdf.Array):
            stack.extend(node)
        elif isinstance(node, pikepdf.Dictionary) and "/S" in node and node.objgen not in seen:
            seen.add(node.objgen)
            if HEADING.match(str(node.S)):
                found.append(node)
            stack.append(node.get("/K"))
    return found


def _box(chars):
    return (min(c["x0"] for c in chars), min(c["top"] for c in chars),
            max(c["x1"] for c in chars), max(c["bottom"] for c in chars))


def _in_margin(box, page):
    x0, top, x1, bottom = box
    band_x, band_y = MARGIN * float(page.width), MARGIN * float(page.height)
    return x1 <= band_x or x0 >= float(page.width) - band_x or bottom <= band_y or top >= float(page.height) - band_y


class _Page:
    """What is measured once per page: drawn shapes and table boxes."""

    def __init__(self, page, body):
        self.page = page
        self.body = body
        area = float(page.width) * float(page.height)
        self.shapes = [o for o in page.rects + page.curves + page.lines
                       if (o["x1"] - o["x0"]) * (o["bottom"] - o["top"]) < LARGE * area]
        self._tables = None

    def tables(self):
        if self._tables is None:
            try:                               # a "table" covering most of the page is a frame around the layout
                area = float(self.page.width) * float(self.page.height)
                self._tables = [t.bbox for t in self.page.find_tables()
                                if (t.bbox[2] - t.bbox[0]) * (t.bbox[3] - t.bbox[1]) < FRAME * area]
            except Exception:
                self._tables = []
        return self._tables


def _reason(chars, page):
    """Why these letters are not a heading, or None."""
    box = _box(chars)
    if sum(1 for c in chars if not c["upright"]) * 2 > len(chars) and _in_margin(box, page.page):
        return "rotated text in the page margin"
    size = max(c["size"] for c in chars)
    if not page.body or size > page.body + 0.5:
        return None
    x0, top, x1, bottom = box
    text = "".join(c["text"] for c in chars)
    if CAPTION.match(text):
        return "a figure or table caption"
    if NUMBERED.match(text):
        return None
    line = sorted((c for c in chars if abs(c["top"] - chars[0]["top"]) < size / 2), key=lambda c: c["x0"])
    if any(b["x0"] - a["x1"] > SPREAD * size for a, b in zip(line, line[1:])):
        return "words from separate places on the page"
    if any(tx0 <= x0 + 1 and x1 <= tx1 + 1 and tt <= top + 1 and bottom <= tb + 1 for tx0, tt, tx1, tb in page.tables()):
        return "words inside a table"
    reach = NEAR * size
    near = [o for o in page.shapes
            if o["x1"] > x0 - reach and o["x0"] < x1 + reach and o["bottom"] > top - reach and o["top"] < bottom + reach]
    across = [o for o in near if o["bottom"] > top and o["top"] < bottom]      # on the words' own line
    along = [o for o in near if o["x1"] > x0 and o["x0"] < x1]                 # over or under the words
    surrounded = (any(o["x1"] <= x0 + size for o in across) and any(o["x0"] >= x1 - size for o in across)
                  or any(top - size <= o["bottom"] <= top + size for o in along)          # closely over and under:
                  and any(bottom - size <= o["top"] <= bottom + size for o in along))     # not a title between tables
    if len(near) >= SHAPES and surrounded:
        return "words inside a drawing"
    return None


def false_headings(path):
    """[(tag object number, reason, text)] for heading tags that are rotated margin text or words in a drawing."""
    glyphs = tag_glyphs(path)
    found = []
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as doc:
        if "/StructTreeRoot" not in pdf.Root:
            return found
        pages = {}
        sizes = [round(c["size"], 1) for chars in glyphs.values() for c in chars if c["text"].strip()]
        body = statistics.mode(sizes) if sizes else 0      # the whole file's: a cover page has few body letters
        for node in _headings(pdf):
            chars = [c for c in glyphs.get(node.objgen, []) if c["text"].strip()]
            numbers = {c["page_number"] for c in chars}
            if not chars or len(numbers) != 1:
                continue
            number = numbers.pop()
            if number not in pages:
                pages[number] = _Page(doc.pages[number - 1], body)
            reason = _reason(chars, pages[number])
            if reason:
                found.append((node.objgen, reason, "".join(c["text"] for c in chars)))
    return found


def demote_false_headings(path):
    """Make each false heading a paragraph. Returns [(reason, text)] for the ones changed."""
    found = false_headings(path)
    if not found:
        return []
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for objgen, _, _ in found:
            pdf.get_object(objgen).S = pikepdf.Name.P
        pdf.save(path)
    fix_heading_levels(path)                   # a demoted H1 must not leave the next heading a skipped level
    return [(reason, text) for _, reason, text in found]
