"""WCAG colour contrast: how far apart a text colour and its background look to the eye.

Only maths, no PDF reading: colours come in as pdfplumber gives them, tuples of numbers from 0 to 1.
Normal text needs 4.5:1, large text 3:1 (WCAG 1.4.3).
"""
import pdfplumber

NORMAL_TEXT_RATIO = 4.5
LARGE_TEXT_RATIO = 3.0


def to_rgb(colour):
    """Tuple to RGB based on values of length 1, 3 or 4.
    If length is 1, it is assumed to be a greyscale value.
    If length is 3, it is assumed to be RGB.
    If length is 4, it is assumed to be CMYK."""
    if isinstance(colour, (int, float)):                # some files give a grey as a bare number: 0.5
        colour = (colour,)
    if not isinstance(colour, (tuple, list)) or not colour or not all(isinstance(p, (int, float)) for p in colour):
        return None                                     # no colour, or a pattern name instead of numbers
    if len(colour) == 1:
        return (colour[0], colour[0], colour[0])
    elif len(colour) == 3:
        return tuple(colour)
    elif len(colour) == 4:
        c, m, y, k = colour
        r = (1-c) * (1-k)
        g = (1-m) * (1-k)
        b = (1-y) * (1-k)
        return (r, g, b)
    return None


def _linear(part):
    """One colour part (0 to 1) as the light it gives off, the way WCAG measures it."""
    return part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4


def luminance(colour):
    """How bright a colour looks: 0 for black, 1 for white. Green counts most, as the eye is most sensitive to it."""
    r, g, b = to_rgb(colour)
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast_ratio(a, b):
    """From 1 (the same colour) to 21 (black on white), whichever colour comes first."""
    lighter, darker = sorted((luminance(a), luminance(b)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def is_large(size, bold=False):
    """Large text in WCAG: at least 18 pt, or at least 14 pt and bold."""
    return size >= 18 or (bold and size >= 14)


def enough_contrast(text, background, large=False):
    """True when the text stands out enough from its background to be read by people with low vision."""
    return contrast_ratio(text, background) >= (LARGE_TEXT_RATIO if large else NORMAL_TEXT_RATIO)


def _covers(outer, inner, slack=0.5):
    """True when box outer (x0, top, x1, bottom) holds all of box inner."""
    return (outer[0] - slack <= inner[0] and outer[1] - slack <= inner[1]
            and outer[2] + slack >= inner[2] and outer[3] + slack >= inner[3])


def _overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _box(thing):
    return (thing["x0"], thing["top"], thing["x1"], thing["bottom"])


def text_colours(page):
    """Each run of text on a pdfplumber page with its own colour and the colour painted behind it:
    [{"text", "colour", "background", "size", "bold", "top"}]. A colour that cannot be trusted is None:
    text over a picture, or text drawn in a pattern."""
    fills = [(_box(rect), to_rgb(rect.get("non_stroking_color"))) for rect in page.rects if rect.get("fill")]
    pictures = [_box(image) for image in page.images]

    def behind(char):
        box = _box(char)
        if any(_overlaps(picture, box) for picture in pictures):
            return None                                         # one colour cannot stand for a photo
        covering = [colour for rect, colour in fills if _covers(rect, box)]
        return covering[-1] if covering else (1, 1, 1)          # drawn last is on top; none means the white page

    runs = []                       # judged letter by letter, so two badges side by side stay two runs
    for char in page.chars:
        background = behind(char)
        key = (round(char["top"]), char.get("non_stroking_color"), round(char["size"], 1), char["fontname"], background)
        if runs and runs[-1]["key"] == key:
            runs[-1]["chars"].append(char)
        else:
            runs.append({"key": key, "chars": [char], "background": background})
    found = []
    for run in runs:
        chars = run["chars"]
        text = "".join(char["text"] for char in chars)
        if not text.strip():
            continue
        found.append({"text": text.strip(), "colour": to_rgb(chars[0].get("non_stroking_color")),
                      "background": run["background"], "size": chars[0]["size"],
                      "bold": "bold" in chars[0]["fontname"].lower(), "top": min(c["top"] for c in chars)})
    return found


def faint_text(path, skip_pages=None):
    """Pages with text that may be too faint to read: [{"page", "lowest_ratio", "text"}], one entry per page,
    holding its lowest contrast ratio (1 decimal) and up to 40 characters of that text."""
    skip_pages = set(skip_pages or ())
    with pdfplumber.open(path) as pdf:
        found = []
        for page in pdf.pages:
            if page.page_number in skip_pages:
                continue
            worst = None
            for run in text_colours(page):
                if run["colour"] is None or run["background"] is None:
                    continue                                    # a colour we cannot trust is not judged
                large = is_large(run["size"], run["bold"])
                faint = not enough_contrast(run["colour"], run["background"], large)
                if faint:
                    ratio = contrast_ratio(run["colour"], run["background"])
                    if worst is None or ratio < worst[0]:
                        worst = (ratio, run["text"])
            if worst:
                found.append({"page": page.page_number, "lowest_ratio": round(worst[0], 1),
                              "text": worst[1][:40]})
        return found
