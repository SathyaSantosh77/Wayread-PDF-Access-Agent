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

Wayread is a free tool that runs on your own computer and makes PDFs easier to use for people who use screen readers. It adds the structure a screen reader needs (headings, reading order, real tables, the document's language and title), reads scanned pages with OCR, and describes charts with a small local model. It always writes a new file and never changes the original, and its report lists plainly anything that still needs a person. A chart it could not describe is listed with a short error id, kept in a small local database (see [Error database](#error-database-sqlite)).

**[Try the demo](https://huggingface.co/spaces/Sathya77/PDF-Access-Agent)** (quick fixes only; chart descriptions need a local model)

---

## What is this?

Wayread is an agent built with LangGraph. It takes a PDF, adds the structure a screen reader needs, checks the result against the PDF/UA-1 standard with veraPDF, repairs what it can, and tries again.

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
| Charts with no description | A local vision model returns the chart type and numbers; our code writes the sentence, says units in words (percent, dollars, euros, pounds, yen) and checks the numbers against those printed on the chart |
| A table that is only a picture | Read by code from its ruling lines and written back as a real, invisible table |
| Fonts missing or with no text mapping, so text is read as wrong letters | Embeds free look-alike fonts and writes the missing Unicode maps |
| Dozens of small standard-rule failures | One small repair per rule, each with an automatic undo |

---

## How it works

One LangGraph pipeline:

1. **Inspect:** copies the file, rejects encrypted PDFs, finds scanned pages.
2. **Coverage:** measures how well the original is already tagged (untagged, badly, partly or fully). A fully tagged file skips steps 3 to 5 and keeps its own tags.
3. **OCR:** only if scanned pages exist.
4. **Tag:** headings, reading order, tables, as a new tag tree.
5. **Carry over:** only when the original had tags: its real image descriptions, heading levels, title and language are copied onto the new tags.
6. **Settings:** language, title and the flags PDF/UA needs.
7. **Placeholders:** clear placeholder text for pictures that have no real description.
8. **Validate:** veraPDF checks PDF/UA-1.
9. **Repair loop:** each failing rule that has a fixer is repaired, the result is checked again, and a repair that breaks the file is undone. The loop stops when nothing fixable is left or a round changes nothing.
10. **Charts** (optional): a local model reads each chart's numbers, our code writes the sentence and checks the numbers against those printed on the chart. A chart that fails at any step keeps its placeholder and is listed in the report with an error id (such as CH-101), and the other charts still go on. The ids are kept in a small database on your own computer that holds only ids, steps, error types, counts and dates, never document text or file paths.
11. **Report:** what was fixed and what needs a person.

Steps 6 to 8 run as one node (`solve`); steps 2 and 5 decide the path with two conditional edges (`route_after_coverage`, `route_after_tag`).

Exit codes: 0 = passed with nothing left for a person, 2 = partly fixed, 1 = error.

---

## Design choices

1. **The model never writes the final sentence.** For a chart, the local vision model only returns the chart type and the numbers, in a fixed JSON shape. Our code writes the sentence, with no trend or interpretation words. If the numbers fail a sanity check, the chart keeps its placeholder. The numbers are then checked against the numbers printed on the chart (Tesseract); when they cannot be confirmed, the description ends by saying the values are estimates.
2. **Tables are read by code, not guessed.** A model only says "this picture is a table". The grid comes from the ruling lines and the words from Tesseract, so no word can be invented.
3. **No silent failures.** Every skip appears in the report. A repair that damages the file is undone, and so is a chart description that fails halfway through being saved.
4. **Fixers do not invent anything.** A fixer fills a gap from information already in the file (its encoding, its font tables). If it cannot work out the real character, it leaves the code out rather than guess.
5. **Good work in the original is kept.** A well-tagged file is not re-tagged, and a real image description is never replaced by a placeholder.
6. **Failures are counted, not hidden, and nothing private is kept.** Every chart failure gets an id in a local database that stores only ids, steps, error types, counts and dates. A problem with the database never stops a run.

---

## Error database (SQLite)

When a chart cannot be described, Wayread notes which of the six chart steps failed (cutting the picture out, asking the model, checking the numbers, writing the sentence, adding the table layer, saving) and the type of error. Each kind of failure gets a short id, numbered by step: CH-1xx for the first step, CH-2xx for the second, and so on. The same failure always gets the same id, so the report says, for example, "page 2 (while cutting the picture out of the page, CH-101)". Ids are numbered on each computer, so the same id on two computers can mean different failures.

**Why it is useful:** the counts show which failures happen most often, so they can be fixed first, and an id gives a short, exact name to mention when reporting a problem. A `solutions` table can record repairs for each id, but Wayread does not apply them automatically yet.

**How it works:** a small SQLite database. SQLite is built into Python, so there is nothing to install. Three tables:

| Table | Holds |
|---|---|
| `steps` | the six chart steps and the first id of each group (101, 201, ... 601) |
| `errors` | one row per kind of failure: id, step, error type, how many times it was seen, first and last time |
| `solutions` | repairs linked to an error id, in the order to try them |

**Privacy:** it stores only ids, steps, error types, counts and dates, never document text or file paths, and the file never leaves your computer. It is kept next to the window's settings (`%APPDATA%\PDFAccess\errors.db` on Windows, `~/.config/PDFAccess/errors.db` elsewhere); set `WAYREAD_ERRORS_DB` to use another file. Deleting the file is safe: a new, empty one is made the next time it is needed. If the database cannot be used, the chart is still reported, just without an id, and the run goes on.

---

## Getting started

**Windows app:** download the zip from the [latest release](../../releases/latest), unzip the whole folder, and run PDFAccess.exe. Java 21 must be installed.

You need Python 3.10+ and Java 11 or newer (Temurin 21 works; Java 8 does not).

```bash
git clone https://github.com/SathyaSantosh77/Wayread-PDF-Access-Agent.git
cd Wayread-PDF-Access-Agent
pip install -r requirements.txt        # or: pip install -e ".[gui]" for the window

python -m pdfaccess check              # shows what is installed
python -m pdfaccess fix "file.pdf"     # repair one file
python -m pdfaccess batch "folder"     # repair every PDF in a folder and measure the results
python -m pdfaccess gui                # the window
python -m pdfaccess tree "file (accessible).pdf"   # print the structure tree
python -m pdfaccess install-right-click   # adds "Make accessible" to the right-click menu (Windows)
```

Optional programs, each making it do more:

| Program | Needed for |
|---|---|
| veraPDF | checking the result against PDF/UA |
| Tesseract, OCRmyPDF, Ghostscript | scanned pages and table pictures |
| Ollama and a vision model: `ollama pull qwen3-vl:4b-instruct` (3.3 GB; any other with `--model`) | chart pictures |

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
| **Fonts** | fontTools; Liberation and DejaVu fonts shipped for embedding |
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
    cidset.py, unicode_map.py, embed_fonts.py, small_fixes.py, control_codes.py, tex_names.py
  fonts/                 # Liberation and DejaVu fonts used for embedding
  describe.py            # sentences for charts and tables, written by code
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
