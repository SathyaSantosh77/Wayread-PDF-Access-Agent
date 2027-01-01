
import io

import pdfplumber
import pikepdf
from PIL import ImageChops, ImageStat

from .contrast import contrast_ratio, to_rgb

MAX_STORED_PIXELS = 13000 * 32 * 32   # bigger stored pictures do not fit the model (16384 tokens of room)
SAME_PICTURE = 12                    # average difference (0-255) below which the stored picture matches the page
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


def _stored(path, page, picture, drawn):
    """The picture's own pixels, exactly as stored in the PDF, or None.

    Re-drawing the page resizes and smooths a chart, and the model reads the smoothed copy worse. So when the area is
    one stored picture, we use its own pixels, but only if they look like what the page shows (`drawn`, the re-drawn
    area). That catches pictures drawn flipped, cut off, with a mask, or with text over them: those keep the re-drawing."""
    images = [image for image in page.images
              if all(abs(image[key] - picture[key]) < 1 for key in ("x0", "top", "x1", "bottom"))]
    if len(images) != 1 or images[0].get("stream") is None or images[0].get("imagemask"):
        return None
    try:
        with pikepdf.open(path) as pdf:
            obj = pdf.get_object((images[0]["stream"].objid, 0))
            stored = pikepdf.PdfImage(obj).as_pil_image().convert("RGB")
    except Exception:                                     # a kind of picture pikepdf cannot decode: re-draw it
        return None
    if stored.width * stored.height > MAX_STORED_PIXELS:
        return None
    small = drawn.convert("RGB").resize((64, 64))
    difference = ImageStat.Stat(ImageChops.difference(stored.resize((64, 64)), small)).mean
    return stored if sum(difference) / 3 < SAME_PICTURE else None


def crop_image(path, picture, resolution=150):
    """Cut one picture out of its page. Return it as PNG bytes.

    `picture` is one item from find_images(): it has page (counted from 1), x0, top, x1, bottom.
    The picture's own stored pixels when they can be used as they are (see _stored), else the area re-drawn
    at `resolution` dots per inch.
    """
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[picture["page"] - 1]                       # picture["page"] counts from 1, the list from 0
        # a picture may reach a little past the page edge (a bleed): only the part on the page can be cut out
        left, top, right, bottom = page.bbox
        area = page.crop((max(picture["x0"], left), max(picture["top"], top),
                          min(picture["x1"], right), min(picture["bottom"], bottom)))
        image = area.to_image(resolution=resolution).original
        inside = area.bbox == (picture["x0"], picture["top"], picture["x1"], picture["bottom"])
        image = (_stored(path, page, picture, image) if inside else None) or image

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
    A box that holds a word which is not a number is a table cell, card or badge, not a bar or slice, so it is
    left out first (a bar may still carry its value, e.g. "42" or "17.5%"). Bars named by a word written inside
    them are missed for now.
    """
    pages = []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            words = [w for w in page.extract_words() if not _is_number(w["text"])]
            rects = [rect for rect in page.rects if not _holds_a_word(rect, words)]
            curves = [curve for curve in page.curves if not _holds_a_word(curve, words)]
            if _looks_like_bars(rects) or _looks_like_slices(curves) or _looks_like_lines(page.lines):
                pages.append(number)
    return pages


def _is_number(text):
    return text.strip("%$€£¥()+-").replace(",", "").replace(".", "", 1).isdigit()


def _holds_a_word(box, words):
    """True when the middle of one of the words lies inside the box."""
    return any(box["x0"] <= (w["x0"] + w["x1"]) / 2 <= box["x1"] and box["top"] <= (w["top"] + w["bottom"]) / 2 <= box["bottom"]
               for w in words)


def colour_only_charts(path, pages):
    """Drawn-chart pages where two or more series look different only by colour:
    [{"page", "series", "lowest_ratio"}]. Series whose colours are 3:1 or more apart stay apart in greyscale,
    so a page is listed only when two of them are closer than that. Stacked bars are not caught yet."""
    pages = set(pages or ())
    found = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            if page.page_number not in pages:
                continue
            worst, most = None, 0
            for colours in _bar_series(page.rects) + _line_series(page.lines, page.curves):
                if len(colours) < 2:
                    continue
                ratio = min(contrast_ratio(a, b) for i, a in enumerate(colours) for b in colours[i + 1:])
                if ratio < 3 and (worst is None or ratio < worst):
                    worst, most = ratio, len(colours)
            if worst is not None:
                found.append({"page": page.page_number, "series": most, "lowest_ratio": round(worst, 1)})
    return found


def _colour(value):
    """A shape's colour rounded to 2 decimals so one colour is one key; None for a pattern or an unknown colour."""
    rgb = to_rgb(value)
    return None if rgb is None else tuple(round(part, 2) for part in rgb)


def _bar_series(rects):
    """For each bar chart on the page, the colours of its series. A chart is 3 or more filled rectangles sharing
    their width and bottom (sideways: their height and left edge) whose lengths differ, so cards, badges and table
    rows are not charts. A series is a colour with 2 or more bars in that chart."""
    charts = []
    for same, base, other in (("width", "bottom", "height"), ("height", "x0", "width")):
        groups = {}
        for rect in rects:
            colour = _colour(rect.get("non_stroking_color"))
            if not rect.get("fill") or min(rect["width"], rect["height"]) <= 2 or colour is None:
                continue
            if all(part > 0.95 for part in colour):              # the white page or a frame, not a bar
                continue
            groups.setdefault((round(rect[same]), round(rect[base])), []).append((colour, round(rect[other])))
        for bars in groups.values():
            if len(bars) >= 3 and len({length for _, length in bars}) >= 2:
                counts = {}
                for colour, _ in bars:
                    counts[colour] = counts.get(colour, 0) + 1
                charts.append([colour for colour, count in counts.items() if count >= 2])
    return charts


def _dash(shape):
    """A line's dash pattern as a tuple, () for a solid line; some files give no dash setting at all."""
    dash = shape.get("dash")
    return tuple(dash[0]) if dash and isinstance(dash[0], (list, tuple)) else ()


def _line_series(lines, curves):
    """The colours of line series that share a dash: a solid and a dashed line can be told apart without colour,
    so only lines drawn the same way are compared. A series is a colour with 2 or more slanted pieces."""
    pieces = {}
    for line in lines:
        if abs(line["x1"] - line["x0"]) > 2 and abs(line["bottom"] - line["top"]) > 2:
            key = (_colour(line.get("stroking_color")), _dash(line))
            pieces[key] = pieces.get(key, 0) + 1
    for curve in curves:                                          # a line drawn as one path of several pieces
        if not curve.get("fill") and curve["width"] > 2 and curve["height"] > 2:
            key = (_colour(curve.get("stroking_color")), _dash(curve))
            pieces[key] = pieces.get(key, 0) + max(len(curve.get("pts", [])) - 1, 1)
    by_dash = {}
    for (colour, dash), count in pieces.items():
        if colour is not None and count >= 2:
            by_dash.setdefault(dash, []).append(colour)
    return list(by_dash.values())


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
    """Bullet dots (a few points wide) are filled curves too, so a slice must be over 5 points each way."""
    return sum(1 for curve in curves if curve.get("fill") and min(curve["width"], curve["height"]) > 5) >= 3


def _looks_like_lines(lines):
    return sum(1 for line in lines if abs(line["x1"] - line["x0"]) > 2 and abs(line["bottom"] - line["top"]) > 2) >= 5
