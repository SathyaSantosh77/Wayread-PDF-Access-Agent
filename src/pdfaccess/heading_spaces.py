"""Give a heading the spaces between its words when the page draws none, so a screen reader does not run them together.

Many files place words by moving the pen ("Trigonometry:" then a gap, then "Bearings") instead of drawing a space
character, or the tagger marks the space characters as decoration. The letters a screen reader gets are then
"Trigonometry:Bearings", and it reads the words as one.

For each heading tag the gaps between its letters are measured from where the letters sit on the page. A gap wider
than the usual gap between its letters by more than GAP of the letter size, or a move to a new line, is where a
space goes. The heading then gets an ActualText with those spaces. Nothing else changes: the letters are the same,
only spaces are added, and a heading that already has its spaces, an ActualText or an Alt is left alone.
"""
import re
import statistics
import unicodedata

import pikepdf

from .tag_glyphs import tag_glyphs

HEADING = re.compile(r"^/H[1-6]?$")
GAP = 0.15               # share of the letter size added to the usual letter gap that makes a word gap


def spaced_text(chars):
    """The letters with a space at every word gap or line break, or None when the letters cannot be read in order."""
    chars = [c for c in chars if c["text"]]
    if not chars or any(unicodedata.bidirectional(ch) in ("R", "AL") for c in chars for ch in c["text"]):
        return None                                  # right-to-left letters are not placed left to right
    if any(not c.get("upright", True) for c in chars):
        return None                                  # turned letters: each one looks like a new line
    size = statistics.median(c["size"] for c in chars)
    same_line = [(a, b) for a, b in zip(chars, chars[1:]) if abs(a["top"] - b["top"]) < size / 2]
    gaps = [b["x0"] - a["x1"] for a, b in same_line if a["text"].strip() and b["text"].strip()]
    usual = statistics.median(gaps) if gaps else 0
    out = [chars[0]["text"]]
    for a, b in zip(chars, chars[1:]):
        if a["text"].isspace() or b["text"].isspace():
            out.append(b["text"])
            continue
        new_line = abs(a["top"] - b["top"]) >= size / 2
        gap = b["x0"] - a["x1"]
        if gap < -size and not new_line:             # drawn out of order: do not guess where the words are
            return None
        if new_line or gap > usual + GAP * size:
            out.append(" ")
        out.append(b["text"])
    text = re.sub(r"\s+", " ", "".join(out)).strip()
    words = text.split()
    if sum(1 for w in words if len(w) == 1 and w.isalpha()) * 2 > len(words):
        return None                                  # mostly single letters: spread-out lettering, not word gaps
    return text


def add_heading_spaces(path):
    """Give headings whose words run together an ActualText with the spaces. Returns the texts given."""
    glyphs = tag_glyphs(path)
    given = []
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        if "/StructTreeRoot" not in pdf.Root:
            return given
        seen, stack = set(), [pdf.Root.StructTreeRoot.get("/K")]
        while stack:
            node = stack.pop()
            if isinstance(node, pikepdf.Array):
                stack.extend(node)
                continue
            if not isinstance(node, pikepdf.Dictionary) or "/S" not in node or node.objgen in seen:
                continue
            seen.add(node.objgen)
            stack.append(node.get("/K"))
            if not HEADING.match(str(node.S)) or "/ActualText" in node or "/Alt" in node:
                continue
            chars = glyphs.get(node.objgen, [])
            if len({c["page_number"] for c in chars}) != 1 or any(
                    isinstance(k, pikepdf.Dictionary) and "/S" in k for k in _kids(node)):
                continue                                 # letters on several pages, or tags inside: leave it
            plain = "".join(c["text"] for c in chars)
            spaced = spaced_text(chars)
            if not spaced or spaced.replace(" ", "") != re.sub(r"\s+", "", plain) or " " not in spaced:
                continue
            if re.sub(r"\s+", " ", plain).strip() == spaced:
                continue                                 # the page already draws its spaces
            node.ActualText = pikepdf.String(spaced)
            given.append(spaced)
        if given:
            pdf.save(path)
    return given


def _kids(node):
    kids = node.get("/K")
    return list(kids) if isinstance(kids, pikepdf.Array) else [kids]
