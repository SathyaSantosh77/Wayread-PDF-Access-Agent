"""Check the vision model's chart numbers against the numbers PRINTED on the chart (read with Tesseract).

The model reads the structure (which bars, which lines, which labels). Ordinary code checks the numbers:
  verified True  - at least 90% of the model's values are printed on the chart (each printed number used once)
  verified False - the chart has printed values, but too many of the model's values are not among them
  verified None  - nothing to check against: no printed values, or Tesseract is missing or failed

Axis scales (a row or column of evenly spaced numbers, such as 0 10 20 30) are not values: they are found and
left out, so a guess that happens to land on a grid line is never "verified". Never raises.
"""
import csv
import io
import subprocess

from PIL import Image

from .describe import parse_number_unit
from .table_grid import find_tesseract

MATCH_SHARE = 0.9          # this share of the model's values must be printed for "verified"
PRINTED_SHARE = 0.6        # fewer printed numbers than this share of the values: nothing to check against
CLOSE = 0.01               # a printed number agrees with a value within 1% of itself
NEAR = 0.05                # ... and is near it within 5%: the value is said with "around"
SCALE = 3                  # pictures are enlarged 3 times: chart labels are small (2 times missed many on ChartQA)
LARGEST_SIDE = 4000        # ... but never beyond this many pixels, to keep Tesseract fast
ALIGN = 6                  # pixels (in the enlarged picture): numbers this close in line are one axis
STRAY_PUNCTUATION = ",;:()[]"


def _run_tesseract(exe, image):
    """Words Tesseract finds in one picture: [(text, left, top, width, height)]. --psm 11 = scattered text."""
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    done = subprocess.run([exe, "stdin", "stdout", "--psm", "11", "tsv"], input=buffer.getvalue(),
                          capture_output=True, timeout=60)
    if done.returncode != 0:
        raise OSError("tesseract failed")
    words = []
    for row in csv.DictReader(io.StringIO(done.stdout.decode("utf-8", "replace")), delimiter="\t",
                              quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") == "5" and text:
            words.append((text, int(row["left"]), int(row["top"]), int(row["width"]), int(row["height"])))
    return words


def _join_thousands(words):
    """"140" and "994" side by side on one line are the one number "140 994" (common in charts)."""
    joined, skip = [], False
    for index, word in enumerate(words):
        if skip:
            skip = False
            continue
        nxt = words[index + 1] if index + 1 < len(words) else None
        if (nxt and word[0].lstrip("-").isdigit() and len(word[0].lstrip("-")) <= 3
                and len(nxt[0].rstrip("%")) == 3 and nxt[0].rstrip("%").isdigit()
                and abs(word[2] - nxt[2]) <= ALIGN and 0 <= nxt[1] - (word[1] + word[3]) <= word[4]):
            joined.append((word[0] + " " + nxt[0], word[1], word[2], nxt[1] + nxt[3] - word[1], word[4]))
            skip = True
        else:
            joined.append(word)
    return joined


def _overlaps(a, b):
    """True when two word boxes cover the same place (the same word read twice)."""
    return not (a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1] or a[2] + a[4] <= b[2] or b[2] + b[4] <= a[2])


def read_printed_numbers(png_bytes):
    """Every number printed on the chart: [(number, unit, (left, top, width, height))], or None when Tesseract
    is missing or fails. Read twice (as it is, and in pure black and white) and merged, because coloured
    labels are often read only by one of the passes. A third pass reads the picture with black and white swapped,
    for white numbers inside dark bars. A later pass only adds numbers in places the earlier passes left empty."""
    exe = find_tesseract()
    if not exe:
        return None
    try:
        image = Image.open(io.BytesIO(png_bytes)).convert("L")
        scale = max(1, min(SCALE, LARGEST_SIDE // max(image.size)))
        image = image.resize((image.width * scale, image.height * scale), Image.LANCZOS)
        black_white = image.point(lambda v: 0 if v < 160 else 255)
        found = []
        for picture in (image, black_white, black_white.point(lambda v: 255 - v)):
            earlier = list(found)
            for text, left, top, width, height in _join_thousands(_run_tesseract(exe, picture)):
                number, unit = parse_number_unit(text.strip(STRAY_PUNCTUATION))
                box = (left, top, width, height)
                if number is not None and not any(_overlaps((0, *box), (0, *b)) for _n, _u, b in earlier):
                    found.append((number, unit, box))
        return found
    except Exception:                                 # a broken picture or a Tesseract problem: nothing to check
        return None


def _is_scale(group, along):
    """True when >= 3 numbers in one line are an axis scale: evenly stepped values (gaps are whole multiples of
    the smallest gap) whose positions follow the values in a straight line. along = 0 for a row, 1 for a column."""
    if len(group) < 3:
        return False
    group = sorted(group, key=lambda item: item[2][along])
    values = [item[0] for item in group]
    places = [item[2][along] + item[2][along + 2] / 2 for item in group]
    gaps = [b - a for a, b in zip(values, values[1:])]
    if any(g == 0 for g in gaps) or not (all(g > 0 for g in gaps) or all(g < 0 for g in gaps)):
        return False
    step = min(abs(g) for g in gaps)
    if any(abs(abs(g) / step - round(abs(g) / step)) > 0.01 for g in gaps):
        return False
    per_unit = (places[-1] - places[0]) / (values[-1] - values[0])
    spread = abs(places[-1] - places[0]) or 1
    return all(abs(places[0] + (v - values[0]) * per_unit - p) <= 0.03 * spread for v, p in zip(values, places))


def axis_scales(printed):
    """The printed numbers that belong to an axis scale (a column with one right edge, or a row with one middle)."""
    on_scale = set()
    for along, key in ((1, lambda b: b[0] + b[2]), (0, lambda b: b[1] + b[3] / 2)):
        groups = []
        for index, (_number, _unit, box) in enumerate(printed):
            for group in groups:
                if abs(key(printed[group[0]][2]) - key(box)) <= ALIGN:
                    group.append(index)
                    break
            else:
                groups.append([index])
        for group in groups:
            if _is_scale([printed[i] for i in group], along):
                on_scale.update(group)
    return on_scale


def _model_values(data):
    """Every number the sentences will say: [(number, unit)]. Values that cannot be read are skipped
    (describe.py refuses those charts anyway)."""
    raw = []
    if isinstance(data.get("values"), list):
        raw += data["values"]
    for entry in data.get("series") or []:
        if isinstance(entry, dict) and isinstance(entry.get("values"), list):
            raw += entry["values"]
    for point in data.get("points") or []:
        if isinstance(point, (list, tuple)):
            raw += list(point)
    stated = data.get("unit") if isinstance(data.get("unit"), str) else None
    parsed = [parse_number_unit(value) for value in raw]
    return [(number, unit or stated) for number, unit in parsed if number is not None]


def _decimals(number):
    text = repr(float(number))
    return 0 if float(number).is_integer() else len(text.split(".")[1])


def agrees(value, printed):
    """True when a model value and a printed number are the same number: within 1%, or the printed number
    rounded to the model's precision (printed 17.75, model 18 or 17.8)."""
    if printed == 0 or value == 0:
        return value == printed
    if abs(value - printed) <= CLOSE * abs(printed):
        return True
    return abs(printed) >= 1 and round(printed, _decimals(value)) == value


def _units_agree(a, b):
    return not a or not b or a == b


def match_count(values, printed):
    """How many model values can be paired with a printed number that agrees, each printed number used at
    most once (a maximum matching, so the order of the values does not matter)."""
    options = [[j for j, (p, pu) in enumerate(printed) if agrees(v, p) and _units_agree(vu, pu)] for v, vu in values]
    owner = {}                                        # printed index -> value index

    def place(i, seen):
        for j in options[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or place(owner[j], seen):
                    owner[j] = i
                    return True
        return False

    return sum(place(i, set()) for i in range(len(values)))


def _usable(data, printed):
    """The printed numbers that can be values: not on an axis scale, and not a label (a year under a bar)."""
    scale = axis_scales(printed)
    labels = {str(c).strip() for c in (data.get("categories") or data.get("labels") or [])}
    usable = [(n, u) for i, (n, u, _b) in enumerate(printed) if i not in scale]
    return [(n, u) for n, u in usable if str(n) not in labels]


def near(value, printed_numbers):
    """True when the value is within 5% of a printed number, but not the same number (see agrees)."""
    return not any(agrees(value, p) for p in printed_numbers) and \
        any(p and abs(value - p) <= NEAR * abs(p) for p in printed_numbers)


def check_chart(data, printed):
    """(verified, details) for one chart. printed = read_printed_numbers(...) (None = could not read)."""
    values = _model_values(data)
    if printed is None:
        return None, "the printed numbers could not be read"
    if not values:
        return None, "no values to check"
    scale = axis_scales(printed)
    usable = _usable(data, printed)
    if len(usable) < PRINTED_SHARE * len(values):
        return None, f"only {len(usable)} printed numbers for {len(values)} values ({len(scale)} on an axis scale)"
    matched = match_count(values, usable)
    detail = f"{matched} of {len(values)} values are printed on the chart ({len(scale)} axis numbers left out)"
    return matched >= MATCH_SHARE * len(values), detail


def verify_chart(png_bytes, data):
    """A copy of data with data["verified"] = True, False or None, and data["verified_detail"]. Never raises."""
    try:
        printed = read_printed_numbers(png_bytes)
        verified, detail = check_chart(data, printed)
        usable = _usable(data, printed or [])
    except Exception as error:                        # never block the description on the check
        verified, detail, usable = None, f"the check failed ({type(error).__name__})", []
    numbers = [n for n, _u in usable]
    values = [v for v, _u in _model_values(data)]
    around = [v for v in values if near(v, numbers)]
    # every value printed or near a printed number: "around" already says which are a little off
    checked = bool(values) and all(v in around or any(agrees(v, p) for p in numbers) for v in values)
    # every value printed with a % sign: they are percentages as printed, even when the model gave no unit
    percent = bool(values) and all(any(agrees(v, n) and u == "%" for n, u in usable) for v in values)
    return dict(data, verified=verified, verified_detail=detail, printed=numbers, around=around, all_checked=checked,
                printed_percent=percent)
