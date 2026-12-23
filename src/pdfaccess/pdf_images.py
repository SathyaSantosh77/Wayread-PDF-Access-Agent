
import io

import pdfplumber

MIN_SIZE = 40       # pictures smaller than this in width or height (points) are icons or bullets: ignore them


def find_images(path):
    """Return every picture worth describing, in reading order (page, then top to bottom, then left to right).

    Each item is a dict: {"page": 1, "x0": 100.0, "top": 142.0, "x1": 300.0, "bottom": 292.0}
    "page" starts at 1. A picture drawn twice is listed twice. Pictures narrower or shorter than
    MIN_SIZE are skipped. A PDF with no pictures gives []. A missing file raises FileNotFoundError.
    """
    found = []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            for image in page.images:
                width = image['x1'] - image['x0']
                height = image['bottom'] - image['top']
                if width < MIN_SIZE or height < MIN_SIZE:
                    continue
                found.append({"page" : number, 
                              "x0" : image['x0'], 
                              "top" : image['top'], 
                              "x1" : image['x1'], 
                              "bottom" : image['bottom']})
        found.sort(key=lambda item: (item["page"], item["top"], item["x0"]))
    return found


def crop_image(path, picture, resolution=150):
    """Cut one picture out of its page. Return it as PNG bytes.

    `picture` is one item from find_images(): it has page (counted from 1), x0, top, x1, bottom.
    Hint: pdfplumber  page.crop((x0, top, x1, bottom))  then  .to_image(resolution=...).original  (a PIL image),
    then save that PIL image as PNG into an io.BytesIO() and return its bytes.
    """
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[picture["page"] - 1]                       # picture["page"] counts from 1, the list from 0
        # a picture may reach a little past the page edge (a bleed): only the part on the page can be cut out
        left, top, right, bottom = page.bbox
        area = page.crop((max(picture["x0"], left), max(picture["top"], top),
                          min(picture["x1"], right), min(picture["bottom"], bottom)))
        image = area.to_image(resolution=resolution).original

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def find_drawn_charts(path):
    """Page numbers that MAY hold a chart drawn with shapes instead of stored as a picture.

    The agent cannot describe those yet in v1, so they are only reported. This is a guess from the shapes
    on the page, so it can be wrong in both directions. Three shapes count as a sign of a chart:
      bars   = 3 or more filled rectangles of the same width but different heights (or the other way round)
      slices = 3 or more filled curves (pie and donut slices)
      lines  = 5 or more slanted line segments (a line chart; tables only use straight lines)
    """
    pages = []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            if _looks_like_bars(page.rects) or _looks_like_slices(page.curves) or _looks_like_lines(page.lines):
                pages.append(number)
    return pages


def _looks_like_bars(rects):
    for same, other in (("width", "height"), ("height", "width")):
        groups = {}
        for rect in rects:
            if rect.get("fill") and min(rect["width"], rect["height"]) > 2:
                groups.setdefault(round(rect[same]), []).append(round(rect[other]))
        if any(len(sizes) >= 3 and len(set(sizes)) >= 2 for sizes in groups.values()):
            return True
    return False


def _looks_like_slices(curves):
    return sum(1 for curve in curves if curve.get("fill")) >= 3


def _looks_like_lines(lines):
    return sum(1 for line in lines if abs(line["x1"] - line["x0"]) > 2 and abs(line["bottom"] - line["top"]) > 2) >= 5
