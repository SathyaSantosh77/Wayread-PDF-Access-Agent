"""Read the page numbers printed on the pages (in the header or footer band), and turn them into PDF page labels,
so the viewer's page box shows "ii" or "3" where the page says so.

Labels are only made when the numbers are read clearly: every run of numbers (roman, then arabic) must be seen on at
least two pages, must count up with the pages, and almost no page may show a number that fits no run.
"""
import re

import pdfplumber

FRONT = 4                   # at most this many unnumbered pages (cover, blank) before the first number
GAP = 30                    # points: a number this far from other words on its line stands on its own
BAND = 0.1                  # the top and bottom tenth of the page, where headers and footers sit
ROMAN = re.compile(r"^(?=[ivxlc]+$)c{0,3}(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$")
ARABIC = re.compile(r"^\d{1,4}$")


def _roman(text):
    text = text.lower()
    if not text or not ROMAN.match(text):
        return None
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    total = 0
    for here, after in zip(text, text[1:] + " "):
        total += -values[here] if after != " " and values[after] > values[here] else values[here]
    return total


def printed_numbers(path):
    """[set of ("D" or "r", value)] per page: the numbers standing alone in the header or footer band."""
    found = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            height = float(page.height)
            here = set()
            words = page.extract_words()
            for word in words:
                if BAND * height < word["top"] and word["bottom"] < (1 - BAND) * height:
                    continue
                text = word["text"].strip("-\u2013\u2014.|[]() ")
                same_line = [w for w in words if abs(w["top"] - word["top"]) < 2 and w is not word]
                near = [w for w in same_line if w["x1"] > word["x0"] - GAP and w["x0"] < word["x1"] + GAP]
                alone = not near or all(w["text"].lower().strip(".:") in ("page", "p", "of", "-", "\u2013", "|")
                                             or ARABIC.match(w["text"]) for w in near)
                line = " ".join(w["text"] for w in sorted(same_line + [word], key=lambda w: w["x0"]))
                counted = re.search(r"\b(?:page\s+)?(\d{1,4})\s*(?:/|of)\s*\d{1,4}\b", line, re.IGNORECASE)
                joined = re.fullmatch(r"(\d{1,4})/\d{1,4}", word["text"])
                if joined and int(joined.group(1)) > 0:               # "3/12" written as one word
                    here.add(("D", int(joined.group(1))))
                    continue
                if counted and word["text"] == counted.group(1):     # "3 / 12" or "Page 3 of 12" beside other words
                    here.add(("D", int(counted.group(1))))
                    continue
                if not alone:
                    continue
                if ARABIC.match(text) and int(text) > 0:
                    here.add(("D", int(text)))
                elif _roman(text):
                    here.add(("r", _roman(text)))
            found.append(here)
    return found


def label_runs(numbers):
    """[(first page index, style "D" or "r" or "" for no number, number of that page)] covering every page from the
    first, or None when the numbers are not clear enough. Up to FRONT pages before the first number (a cover, a blank
    page) get an empty label, since they print none."""
    runs, current, stray = [], None, 0          # current: [start, style, offset, pages that agree, last agreeing page]
    for index, here in enumerate(numbers):
        if current and (current[1], index + current[2]) in here:
            current[3] += 1
            current[4] = index
            continue
        if not here:
            continue
        style, value = min(here, key=lambda n: (n[0] != "r", n[1]))      # roman first: front matter comes first
        if current and current[3] < 2:
            stray += current[3]
            runs.pop()
        current = [index, style, value - index, 1, index]
        runs.append(current)
    if current and current[3] < 2:
        stray += current[3]
        runs.pop()
    seen = sum(1 for here in numbers if here)
    if not runs or stray > 0.1 * seen:
        return None
    labelled, earliest = [], 0
    for start, style, offset, _, last in runs:
        first = min(max(earliest, 1 - offset), start)    # back to the earliest page the run can number (from 1)
        labelled.append((first, style, first + offset))
        earliest = last + 1
    if labelled[0][0] > FRONT:
        return None                                      # many pages before the first number: not clear
    if labelled[0][0]:
        labelled.insert(0, (0, "", 0))
    return labelled
