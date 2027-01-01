"""WCAG colour contrast: how far apart a text colour and its background look to the eye.

Only maths, no PDF reading: colours come in as pdfplumber gives them, tuples of numbers from 0 to 1.
Normal text needs 4.5:1, large text 3:1 (WCAG 1.4.3).
"""

NORMAL_TEXT_RATIO = 4.5
LARGE_TEXT_RATIO = 3.0


def to_rgb(colour):
    """Tuple to RGB based on values of length 1, 3 or 4.
    If length is 1, it is assumed to be a greyscale value.
    If length is 3, it is assumed to be RGB.
    If length is 4, it is assumed to be CMYK."""
    if not colour:
        return None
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
