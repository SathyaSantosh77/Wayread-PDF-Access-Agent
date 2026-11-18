"""Read a picture of a table without guessing.

A vision model is good at saying "this is a table", but it guesses where the rows and columns are.
So the structure and the words come from code instead:

  1. The ruling lines in the picture give the grid. Rows and columns are counted, not guessed.
  2. Tesseract (the OCR program we already use for scans) reads the real words in each cell,
     so no word can be invented.
  3. Ink that is not text (an arrow, a symbol, a drawing) is noticed and counted in data["drawings"], so the report
     can say it is not described. We never guess what it means, and nothing about it is added to the spoken text.
  4. If the grid is unclear or a word is read with low certainty, we give up and return a reason.
     The caller then keeps the honest placeholder. A wrong table is worse than no table.

read_table(png_bytes) -> (data, None) on success, or (None, reason) on failure.
data is the same shape describe_table() already writes sentences from: {"type", "title", "columns", "rows"}.
"""
import csv
import io
import os
import shutil
import subprocess

from PIL import Image, ImageChops, ImageDraw

DARK = 128                    # a pixel darker than this (0 black .. 255 white) is ink
LINE_SHARE = 0.6              # a row or column of pixels is a ruling line when this share of it is ink
MIN_CONFIDENCE = 50           # Tesseract's own certainty (0 to 100) below this means "do not trust the word"
DRAWING_PIXELS = 60           # this much ink outside every word means a drawing or symbol is in the cell
SCALE = 2                     # cells are enlarged before reading: Tesseract does better on larger text
DRAWING = "[drawing or symbol]"


def find_tesseract():
    """Where Tesseract is, or None. Tries PATH first, then the TESSERACT_CMD setting, then the folders the Windows
    installer uses (it often does not add itself to PATH)."""
    found = shutil.which("tesseract")
    if found:
        return found
    candidates = [os.environ.get("TESSERACT_CMD", "")]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs") if os.environ.get("LOCALAPPDATA") else None):
        if base:
            candidates.append(os.path.join(base, "Tesseract-OCR", "tesseract.exe"))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _lines(profile, share=LINE_SHARE):
    """Positions of ruling lines. profile = ink share (0 to 255) of each row (or column).
    Neighbouring positions are one thick line: they are merged and their centre is returned."""
    found, start = [], None
    for position, value in enumerate(list(profile) + [0]):
        if value >= share * 255 and start is None:
            start = position
        elif value < share * 255 and start is not None:
            found.append((start + position - 1) // 2)
            start = None
    return found


def _find_grid(ink):
    """Return (x_lines, y_lines), or None when the picture has no clear grid."""
    width, height = ink.size
    rows = list(ink.resize((1, height), Image.BOX).tobytes())
    y_lines = _lines(rows)
    if len(y_lines) < 3:
        return None
    top, bottom = y_lines[0], y_lines[-1]
    strip = ink.crop((0, top, width, bottom + 1))
    columns = list(strip.resize((width, 1), Image.BOX).tobytes())
    x_lines = _lines(columns)
    if len(x_lines) < 3:
        return None
    return x_lines, y_lines


def _ocr(image):
    """Read the words in a picture. Return (words, error). words = [(text, confidence, left, top, width, height)]
    in reading order, in the coordinates of the picture given."""
    exe = find_tesseract()
    if not exe:
        return None, ("Tesseract was not found, so the words in the table cannot be read. Install it "
                      "(see the README) or set TESSERACT_CMD to its full path")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    try:
        done = subprocess.run([exe, "stdin", "stdout", "--psm", "6", "tsv"], input=buffer.getvalue(),
                              capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None, "Tesseract could not be run on the table."
    if done.returncode != 0:
        return None, "Tesseract could not read the table."
    words = []
    for row in csv.DictReader(io.StringIO(done.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        try:
            words.append((text, float(row["conf"]), int(row["left"]), int(row["top"]),
                          int(row["width"]), int(row["height"]),
                          (int(row["block_num"]), int(row["par_num"]), int(row["line_num"]), int(row["word_num"]))))
        except (KeyError, ValueError):
            continue
    words.sort(key=lambda w: w[6])
    return [w[:6] for w in words], None


def _read_cell(gray, ink, box):
    """Read one cell. Return (text, error). The text ends with a marker when the cell holds ink that is not text."""
    left, top, right, bottom = box
    if right - left < 6 or bottom - top < 6:
        return "", None
    cell_ink = ink.crop(box)
    if cell_ink.histogram()[255] < 8:                       # (almost) no ink at all: an empty cell
        return "", None
    cell = gray.crop(box)
    big = cell.resize((cell.width * SCALE, cell.height * SCALE), Image.LANCZOS)
    padded = Image.new("L", (big.width + 20, big.height + 20), 255)
    padded.paste(big, (10, 10))
    words, error = _ocr(padded)
    if error:
        return None, error
    # a "word" with no letter or digit (a bar, a dash, an arrow head) is a symbol, not text: it is marked, not read
    symbols = [w for w in words if not any(ch.isalnum() for ch in w[0])]
    words = [w for w in words if any(ch.isalnum() for ch in w[0])]
    if any(conf < MIN_CONFIDENCE for _, conf, *_ in words):
        return None, "a word in the table was read with too little certainty"

    covered = Image.new("L", cell.size, 0)                  # white where a word was read
    draw = ImageDraw.Draw(covered)
    for _, _, x, y, w, h in words:               # only real words cover ink; a symbol stays "outside"
        x, y, w, h = (x - 10) // SCALE, (y - 10) // SCALE, w // SCALE, h // SCALE
        draw.rectangle((x - 4, y - 4, x + w + 4, y + h + 4), fill=255)
    outside = ImageChops.subtract(cell_ink, covered)
    text = " ".join(word[0] for word in words)
    if symbols or outside.histogram()[255] >= DRAWING_PIXELS:
        text = (text + " " + DRAWING).strip()
    return text, None


def _read_strip(gray, ink, box):
    """Text of a strip above or below the grid (the table's title). '' when there is none or it is unclear."""
    left, top, right, bottom = box
    if bottom - top < 12:
        return ""
    text, _ = _read_cell(gray, ink, box)
    return "" if not text or DRAWING in text else text


def read_table(png_bytes):
    """Read a picture of a table. Return (data, None), or (None, reason)."""
    try:
        gray = Image.open(io.BytesIO(png_bytes)).convert("L")
    except Exception:
        return None, "the picture could not be opened"
    ink = gray.point(lambda p: 255 if p < DARK else 0)
    grid = _find_grid(ink)
    if grid is None:
        return None, "no clear grid of lines was found in the picture"
    x_lines, y_lines = grid

    table = []
    for r in range(len(y_lines) - 1):
        row = []
        for c in range(len(x_lines) - 1):
            box = (x_lines[c] + 3, y_lines[r] + 3, x_lines[c + 1] - 2, y_lines[r + 1] - 2)
            text, error = _read_cell(gray, ink, box)
            if error:
                return None, error
            row.append(text)
        table.append(row)

    # A drawing is NOT written into the spoken text (it only confused listeners). We count the cells that had one,
    # so the report can tell a person that something in the table is not described.
    drawings = sum(DRAWING in cell for row in table for cell in row)
    table = [[cell.replace(DRAWING, "").strip() for cell in row] for row in table]
    columns = table[0]
    if not any(columns):
        return None, "the first row of the table has no readable column names"
    rows = table[1:]

    width, height = gray.size
    below = _read_strip(gray, ink, (0, y_lines[-1] + 4, width, height))
    above = _read_strip(gray, ink, (0, 0, width, y_lines[0] - 3)) if y_lines[0] > 15 else ""
    return {"type": "table", "title": below or above, "columns": columns, "rows": rows, "drawings": drawings,
            "geometry": {"x_lines": x_lines, "y_lines": y_lines, "size": gray.size}}, None
