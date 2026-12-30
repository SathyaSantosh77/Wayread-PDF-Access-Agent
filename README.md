# Wayread

[![CI](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/actions/workflows/ci.yml/badge.svg)](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/actions/workflows/ci.yml)
[![Deploy Space](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/actions/workflows/deploy-space.yml/badge.svg)](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/actions/workflows/deploy-space.yml)
[![Release](https://img.shields.io/github/v/release/SathyaSantosh77/Wayread-PDF-Access-Agent)](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/releases/latest)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.13-blue?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white)](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/releases/latest)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-D7FF64?logo=ruff&logoColor=black)](https://github.com/astral-sh/ruff)
[![Demo](https://img.shields.io/badge/demo-Hugging%20Face%20Space-FFD21E?logo=huggingface&logoColor=black)](https://huggingface.co/spaces/Sathya77/PDF-Access-Agent)
[![Last commit](https://img.shields.io/github/last-commit/SathyaSantosh77/Wayread-PDF-Access-Agent)](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/commits/main)
[![Issues](https://img.shields.io/github/issues/SathyaSantosh77/Wayread-PDF-Access-Agent)](https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent/issues)

**Make any PDF readable with a screen reader. Free, and it runs on your own computer.**

Wayread makes PDFs easier to use for people who use screen readers. It adds the structure a screen reader needs (headings, reading order, real tables, the document's language and title), reads scanned pages with OCR, and describes charts with a small local model. It always writes a new file and never changes the original, and its report lists plainly anything that still needs a person. A chart it could not describe is listed with a short error id, kept in a small local database (see [Error database](#error-database-sqlite)).

**[Try the demo](https://huggingface.co/spaces/Sathya77/PDF-Access-Agent)** (quick fixes only; chart descriptions need a local model)

---

## What is this?

Wayread is an agent built with LangGraph. It takes a PDF, adds the structure a screen reader needs, checks the result against the PDF/UA-1 standard with veraPDF, repairs what it can, and tries again. Chart failures are recorded in a local SQLite database.

It is built for people who use screen readers such as NVDA. Every message it shows can be read by a screen reader, and it works from the keyboard.

---

## What it fixes (currently)

| Problem a screen-reader user hits | What Wayread does |
|---|---|
| No headings, so no way to jump around | Adds headings, lists and reading order with the open-source tagger OpenDataLoader |
| A file that is already well tagged | Measures the existing tags first. A fully tagged file is kept as it is; when tags are rebuilt, the original's image descriptions, heading levels, title and language are carried over |
| Tables read as loose words | Adds real table tags with header cells |
| Document language and title missing | Detects and sets them (the reader picks the right voice). A valid language set by the author is kept; it is only replaced when the text clearly reads as another language (at least 200 letters, at least 95% sure) |
| Scanned pages are only pictures | Reads them with OCR (OCRmyPDF and Tesseract) |
| Pictures announced as "image 3" | Replaces the fake text with "No description available yet" and lists it in the report. A real description is never replaced by a placeholder |
| Pictures skipped by the screen reader because they have no tag | Gives a real picture (logos included) its own Figure tag with the placeholder, in reading order. Only the marking changes, so the page looks the same. Bullets and icons under 40 pt, pictures repeated on three or more pages, full-page backgrounds and scanned pages are left alone |
| Charts with no description | A local vision model returns the chart type and numbers; The description starts with the model's short overview, marked "AI description.", then "Details:" and the sentence Wayread writes from the numbers, with units in words (percent, dollars, euros, pounds, yen; "5.7 billion pounds" when the axis says billion). The numbers are checked against those printed on the chart: a value a little off a printed one is said with "around". A chart whose model answer has no numbers gets the overview alone. Each picture is paired with its Figure tag by where it sits on the page, never by order alone; a page where that is not certain is skipped and logged. A chart that cannot be described keeps its placeholder and gets an error id (such as CH-101) |
| A table that is only a picture | Read by code from its ruling lines and written back as a real, invisible table |
| Links that say only "link", or that a screen reader never finds | Gives each link a description (the words it sits on, else its web address or page) and a Link tag placed where the link is in reading order |
| Heading levels that jump (H1 then H3) | Renumbers them so no level is skipped, keeping their order |
| Fonts missing or with no text mapping, so text is read as wrong letters | Embeds free look-alike fonts and writes the missing Unicode maps, including maths (TeX), Symbol, dingbat and OCR text-layer fonts. ZapfDingbats (form check boxes) and Symbol get the URW fonts with the same glyphs and widths. Also finds fonts inside drawing blocks or written straight into a page, and repairs font programs stored under the wrong label (such as the arXiv side stamp) |
| Letter widths that disagree with the embedded font | Corrects the widths inside the font program, so the page does not move |
| Dozens of small standard-rule failures | One small repair per rule, each with an automatic undo |

---

## See it in action

https://github.com/user-attachments/assets/173354a1-b7eb-4cad-96de-b8ea876f0c8a

---

## How it works

One LangGraph pipeline:

1. **Inspect:** copies the file, rejects encrypted PDFs, finds scanned pages.
2. **Coverage:** measures how well the original is already tagged (untagged, badly, partly or fully). A fully tagged file skips steps 3 to 5 and keeps its own tags.
3. **OCR:** only if scanned pages exist. OCR is stopped after 30 minutes, and those pages are listed in the report.
4. **Tag:** headings, reading order, tables, as a new tag tree.
5. **Carry over:** only when the original had tags: its real image descriptions, heading levels, title and language are copied onto the new tags.
6. **Settings:** language, title and the flags PDF/UA needs.
7. **Placeholders:** real pictures with no tag get a Figure tag, and pictures with no real description get clear placeholder text.
8. **Validate:** veraPDF checks PDF/UA-1.
9. **Repair loop:** each failing rule that has a fixer is repaired, the result is checked again, and a repair that breaks the file is undone. The loop stops when nothing fixable is left or a round changes nothing.
10. **Charts and report:** a local model reads each chart's numbers (optional), then the sentence is written and the numbers are checked against those printed on the chart. A chart that fails at any step keeps its placeholder and is listed in the report with an error id (such as CH-101), and the other charts still go on. A picture the model is too slow on also keeps its placeholder; after two in a row, the rest are skipped. Finally, the report lists what was fixed and what needs a person.

Steps 6 to 8 run as one node (`solve`); steps 2 and 5 decide the path with two conditional edges (`route_after_coverage`, `route_after_tag`).

Exit codes: 0 = passed with nothing left for a person, 2 = partly fixed, 1 = error.

---

## Design choices

1. **The model never writes the numbers it says.** For a chart, the local vision model returns the chart type, the numbers and a short overview, in a fixed JSON shape. Wayread writes the sentence with the numbers, with no trend or interpretation words. The overview is kept only within 40 words, always marked "AI description.", and a number in it only when that number is printed on the chart. If the numbers fail a sanity check, the chart keeps its placeholder. The numbers are then checked against those printed on the chart (Tesseract): a value a little off a printed one is said with "around", and when values cannot be confirmed at all, the description ends by saying they are estimates. A line chart whose points skip every other quarter or month says points may be missing.
2. **Tables are read by code, not guessed.** A model only says "this picture is a table". The grid comes from the ruling lines and the words from Tesseract, so no word can be invented.
3. **No silent failures.** Every skip appears in the report. A repair that damages the file is undone, and so is a chart description that fails halfway through being saved. Every chart failure gets an id in the [error database](#error-database-sqlite), and a problem with the database never stops a run.
4. **Fixers do not invent anything.** A fixer fills a gap from information already in the file (its encoding, its font tables). If it cannot work out the real character, it leaves the code out rather than guessing.
5. **Good work in the original is kept.** A well-tagged file is not re-tagged, and a real image description is never replaced by a placeholder.

---

## Error database (SQLite)

Wayread keeps a small SQLite database of the ways chart descriptions fail, so the most common failures can be found and fixed first, and each one has a short, exact name to quote when reporting a problem.

**How a failure becomes an id:**

1. A chart goes through six steps. If one of them raises an unexpected error, or the model takes too long, the chart keeps its placeholder and the other charts go on.
2. Wayread looks up that step and the error's type (for example `OSError`) in the database.
3. If this failure was seen before, its count goes up by one and its last-seen time is updated. If not, it gets the next free id in its step's group.
4. The id is added to the report line, for example "page 2 (while cutting the picture out of the page, CH-101)".

| Step | Ids |
|---|---|
| 1. cutting the picture out of the page | CH-101 to CH-199 |
| 2. reading the chart with the model | CH-201 to CH-299 |
| 3. checking the values | CH-301 to CH-399 |
| 4. writing the sentence | CH-401 to CH-499 |
| 5. adding the real table | CH-501 to CH-599 |
| 6. saving the description | CH-601 to CH-699 |

Ids are numbered on each computer, so the same id on two computers can mean different failures.

**Tables:**

| Table | Columns |
|---|---|
| `steps` | `step` (1 to 6), `name`, `first_id` (101, 201, ... 601) |
| `errors` | `id` (e.g. CH-101), `step`, `error_type`, `times_seen`, `first_seen`, `last_seen` |
| `solutions` | `solution_id`, `error_id`, `position` (the order to try them), `repair`, `max_tries`, `user_message` |

Solutions are added by hand for now; Wayread does not apply them automatically yet.

**Why it is built this way:**

- Only the step and the error's type are stored, never the error's message, which can hold document text or a file path.
- Each step and error type pair is unique, so one kind of failure always keeps one id.
- Foreign keys are on, so an error must belong to a real step and a solution to a real error.
- The database is opened only when a chart fails, and closed straight after.
- If it cannot be used (missing folder rights, a locked or damaged file), the chart is still reported without an id and the run goes on.

**Where it is kept:** next to the window's settings: `%APPDATA%\PDFAccess\errors.db` on Windows, `~/.config/PDFAccess/errors.db` elsewhere. Set `WAYREAD_ERRORS_DB` to use another file. It never leaves your computer, and deleting it is safe: a new, empty one is made the next time a chart fails.

**To see the errors, most frequent first** (needs Wayread installed with pip, and at least one failed chart so the file exists):

```bash
python -c "from pdfaccess.errors_db import ErrorsDB, default_path; db = ErrorsDB(default_path()); [print(*row) for row in db.conn.execute('SELECT id, error_type, times_seen, last_seen FROM errors ORDER BY times_seen DESC')]"
```

---

## Getting started

**Windows app:** download the zip from the [latest release](../../releases/latest), unzip the whole folder, and run PDFAccess.exe. Java 21 must be installed.

You need Python 3.10+ and Java 11 or newer (Temurin 21 works; Java 8 does not).

```bash
git clone https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent.git
cd Wayread-PDF-Access-Agent
pip install -r requirements.txt        # or: pip install -e ".[gui]" for the window

python -m pdfaccess check              # show what is installed
python -m pdfaccess fix "file.pdf"     # repair one file
python -m pdfaccess batch "folder"     # repair every PDF in a folder and measure the results
python -m pdfaccess gui                # the window
python -m pdfaccess tree "file (accessible).pdf"   # print the structure tree
python -m pdfaccess install-right-click   # add "Make accessible" to the right-click menu (Windows)
```

Optional programs, each making it do more:

| Program | Needed for |
|---|---|
| veraPDF | checking the result against PDF/UA |
| Tesseract, OCRmyPDF, Ghostscript | scanned pages and table pictures |
| Ollama and a vision model: `ollama pull qwen3-vl:4b-instruct` (3.3 GB; any other with `--model`) | chart pictures |

The error database needs nothing extra (SQLite is part of Python). To keep it somewhere else, set `WAYREAD_ERRORS_DB` to a file path before running.

A real structure tree from a repaired file (`pdfaccess tree`):

```
H1  (page 1)
P  (page 1)
H2  (page 1)
P  (page 1)
L  (page 1)
  LI  (page 1)
    Lbl  (page 1)
    LBody  (page 1)
```

---

## Tech stack

| | |
|---|---|
| **Agent framework** | LangGraph |
| **PDF editing** | pikepdf, pypdf, pdfplumber, Pillow |
| **Tagging** | OpenDataLoader PDF (Java) |
| **Checking** | veraPDF 1.28 (PDF/UA-1) |
| **Fonts** | fontTools; Liberation, DejaVu and URW (ZapfDingbats, Symbol) fonts shipped for embedding. The two URW font files in `fonts/urw/` (D050000L, StandardSymbolsPS) come unmodified from Artifex's [urw-base35-fonts](https://github.com/ArtifexSoftware/urw-base35-fonts) under AGPL-3.0 with the font embedding exception; see `fonts/urw/LICENSE` and `COPYING` |
| **OCR** | OCRmyPDF, Tesseract, Ghostscript |
| **Chart model** | Ollama, `qwen3-vl:4b-instruct` (local) |
| **Window** | wxPython, packaged with PyInstaller |
| **Demo** | Gradio on a Hugging Face Space |
| **Error database** | SQLite (Python's built-in sqlite3) |
| **Tests** | pytest |

---

## Project structure

```
src/pdfaccess/
  graph.py               # the LangGraph pipeline
  cli.py, gui.py         # command line and window
  nodes/                 # one file per step: inspect, coverage, ocr, tag, carry_over, metadata,
                         #   placeholders, solve, validate, apply_fixers, describe_charts, report
  fixers/                # one repair per veraPDF rule
    registry.py          #   rule id -> fixer (adding a fixer is one line)
    cidset.py, unicode_map.py, embed_fonts.py, small_fixes.py, control_codes.py, tex_names.py,
    links.py, headings.py, glyph_widths.py
    untagged_pictures.py #   Figure tags for real pictures that have none (run by the placeholders step)
  fonts/                 # Liberation and DejaVu fonts used for embedding; urw/ holds the URW fonts for ZapfDingbats and Symbol
  describe.py            # sentences for charts and tables, written by code
  matching.py            # pairs each picture with its Figure tag by place on the page
  chart_model.py         # the only code that talks to the local model (DEFAULT_MODEL, the JSON schema)
  chart_check.py         # checks the model's numbers against numbers printed on the chart
  table_grid.py, table_layer.py   # tables read from pictures, written back as real tables
  batch.py               # runs a whole folder and counts the results
  errors_db.py           # the local error database: ids for failed charts and their repairs
tests/                   # unit tests that build their own small PDFs
docs/                    # walkthroughs and change log
```

---

## Tests

```bash
pip install pytest reportlab
python -m pytest -q
```

Tests that need outside programs are skipped when those are missing. Tests never touch your real error database: they use one in memory or in a temporary folder. The same tests run on every push (see `.github/workflows/ci.yml`).
