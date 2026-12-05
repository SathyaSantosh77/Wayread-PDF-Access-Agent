# Wayread

![CI](https://github.com/SathyaSantosh77/pdf-access-agent/actions/workflows/ci.yml/badge.svg)

**Make any PDF readable with a screen reader. Free, local, and honest about what it could not fix.**

> A blind student opens a course PDF and hears a wall of text with no headings, no tables and "image 3" for every chart. Wayread repairs the file, checks its own work, and tells you plainly what still needs a person.

**[Try the demo](https://huggingface.co/spaces/Sathya77/PDF-Access-Agent)** (quick fixes only; chart descriptions need a local model)

---

## What is this?

Wayread (command name `pdfaccess`) is an agent built with LangGraph. It takes a PDF, adds the structure a screen reader needs, checks the result against the PDF/UA-1 standard with veraPDF, repairs what it can, and tries again.

It is built around one person: a **blind or low-vision student** who opens a course PDF with a screen reader such as NVDA. Every message it shows can be read by a screen reader, and it works from the keyboard.

---

## What it fixes (currently)

| Problem a screen-reader user hits | What Wayread does |
|---|---|
| No headings, so no way to jump around | Adds headings, lists and reading order with the open-source tagger OpenDataLoader |
| A file that is already well tagged | Measures the existing tags first. A fully tagged file is kept as it is; when tags are rebuilt, the original's image descriptions, heading levels, title and language are carried over |
| Tables read as loose words | Adds real table tags with header cells |
| Document language and title missing | Detects and sets them (the reader picks the right voice). A valid language set by the author is kept; it is only replaced when the text clearly reads as another language (at least 200 letters, at least 95% sure) |
| Scanned pages are only pictures | Reads them with OCR (OCRmyPDF and Tesseract) |
| Pictures announced as "image 3" | Replaces the fake text with an honest "No description available yet" and lists it in the report. A real description is never replaced by a placeholder |
| Charts with no description | A local vision model returns the chart type and numbers; our code writes the sentence, says units in words (percent, dollars, euros, pounds, yen) and checks the numbers against those printed on the chart |
| A table that is only a picture | Read by code from its ruling lines and written back as a real, invisible table |
| Fonts missing or with no text mapping, so text is read as wrong letters | Embeds free look-alike fonts and writes the missing Unicode maps |
| Dozens of small standard-rule failures | One small repair per rule, each with an automatic undo |

---

## Results

Measured on **29 openly licensed PDFs** (MIT OpenCourseWare, Government of Canada, Statistics Canada) with veraPDF 1.28.2, OCR on, no chart model. The PDFs are not in this repository; see `sample-pdfs/SOURCES.md`. Measured 2026-11-24 in a Linux test environment; your Windows PC may differ slightly.

| Category | Result |
|---|---|
| Document language set | 29 of 29 |
| Document title shown | 29 of 29 |
| Tagged | 29 of 29 |
| Headings found | 25 of 29 (three scans and one worksheet have none) |
| Tables with header cells | 10 of 10 files that contain tables (37 tables) |
| Pictures with alt text (real or an honest placeholder) | 1038 of 1038 |
| Scanned pages read with OCR | 36 of 36 |
| **Whole file passes PDF/UA-1** | **24 of 29** |

How the last row grew, one kind of repair at a time: **4, then 5, then 17, then 21, then 24** files out of 29.

**Charts.** Measured on 50 charts from the public ChartQA test set (bar, line and pie) with the default model `qwen3-vl:4b-instruct`, 2026-12-05:

| Category | Result |
|---|---|
| Charts described (the rest keep an honest placeholder) | 48 of 50 |
| Values within 5% of the true data table | 584 of 673 (86.8%) |
| Charts whose values were all found printed on the chart ("verified") | 25 (97.4% of their values right) |
| Time per chart | about 10 s (median 9.9 s) |
| Two runs | identical results |

50 charts is a small sample. A chart that cannot be verified still gets its description, ending with "These values are estimates read from the picture and may be a little off."

---

## How it works

One LangGraph pipeline:

1. **Inspect:** copies the file, rejects encrypted PDFs, finds scanned pages.
2. **Coverage:** measures how well the original is already tagged (untagged, badly, partly or fully). A fully tagged file skips steps 3 to 5 and keeps its own tags.
3. **OCR:** only if scanned pages exist.
4. **Tag:** headings, reading order, tables, as a new tag tree.
5. **Carry over:** only when the original had tags: its real image descriptions, heading levels, title and language are copied onto the new tags.
6. **Settings:** language, title and the flags PDF/UA needs.
7. **Placeholders:** honest text for pictures that have no real description.
8. **Validate:** veraPDF checks PDF/UA-1.
9. **Repair loop:** each failing rule that has a fixer is repaired, the result is checked again, and a repair that breaks the file is undone. The loop stops when nothing fixable is left or a round changes nothing.
10. **Charts** (optional): a local model reads each chart's numbers, our code writes the sentence and checks the numbers against those printed on the chart.
11. **Report:** what was fixed and what needs a person.

Steps 6 to 8 run as one node (`solve`); steps 2 and 5 decide the path with two conditional edges (`route_after_coverage`, `route_after_tag`).

Exit codes: 0 = passed with nothing left for a person, 2 = partly fixed, 1 = error.

---

## Design choices

1. **The model never writes the final sentence.** For a chart, the local vision model only returns the chart type and the numbers, in a fixed JSON shape. Our code writes the sentence, with no trend or interpretation words. If the numbers fail a sanity check, the chart keeps its placeholder. The numbers are then checked against the numbers printed on the chart (Tesseract); when they cannot be confirmed, the description ends by saying the values are estimates.
2. **Tables are read by code, not guessed.** A model only says "this picture is a table". The grid comes from the ruling lines and the words from Tesseract, so no word can be invented.
3. **No silent failures.** Every skip appears in the report. A repair that damages the file is undone.
4. **Fixers do not invent anything.** A fixer fills a gap from information already in the file (its encoding, its font tables). If it cannot work out the real character, it leaves the code out rather than guess.
5. **Good work in the original is kept.** A well-tagged file is not re-tagged, and a real image description is never replaced by a placeholder.

---

## Related work

This is not the first open-source PDF remediator, and the plain pipeline (tag, set language, validate with veraPDF, local model for alt text) is not new.

- **pdf-a11y** and **accesspdf**: free, local tools that tag PDFs and draft alt text with local vision models.
- **NVDA add-ons** such as AI Content Describer and Vision Assistant Pro describe an image on demand. They speak to one user and do not change the file.
- **Commercial services** (for example CommonLook, Equidox, Grackle) fix files for institutions at a cost.
- **OpenDataLoader PDF** does the tagging step in Wayread. Wayread builds on it.

What is different, in the tools reviewed: chart descriptions built from extracted data and written by code, tables read by code, a repair loop with one small fixer per standard rule and an undo for each, honest placeholders, a blind student as the person who runs it, and a published results table. Details and sources: `docs/related-work-and-novelty.md`.

---

## Getting started

**Windows app:** download the zip from the [latest release](../../releases/latest), unzip the whole folder, and run PDFAccess.exe. Java 21 must be installed.

You need Python 3.10+ and Java 11 or newer (Temurin 21 works; Java 8 does not).

```bash
git clone https://github.com/SathyaSantosh77/pdf-access-agent.git
cd pdf-access-agent
pip install -r requirements.txt        # or: pip install -e ".[gui]" for the window

python -m pdfaccess check              # shows what is installed
python -m pdfaccess fix "file.pdf"     # repair one file
python -m pdfaccess gui                # the window
python -m pdfaccess tree "file (accessible).pdf"   # print the structure tree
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
| **Tests** | pytest |

---

## Project structure

```
src/pdfaccess/
  graph.py               # the LangGraph pipeline
  cli.py, gui.py         # command line and window
  nodes/                 # one file per step: inspect, coverage, ocr, tag, carry_over, metadata,
                         #   placeholders, validate, apply_fixers, describe_charts, report
  fixers/                # one repair per veraPDF rule
    registry.py          #   rule id -> fixer (adding a fixer is one line)
    cidset.py, unicode_map.py, embed_fonts.py, small_fixes.py, control_codes.py, tex_names.py
  fonts/                 # Liberation and DejaVu fonts used for embedding
  describe.py            # sentences for charts and tables, written by code
  chart_model.py         # the only code that talks to the local model (DEFAULT_MODEL, the JSON schema)
  chart_check.py         # checks the model's numbers against numbers printed on the chart
  table_grid.py, table_layer.py   # tables read from pictures, written back as real tables
tests/                   # unit tests that build their own small PDFs
docs/                    # walkthroughs, change log, related work
```

---

## Tests

```bash
pip install pytest reportlab
python -m pytest -q
```

Tests that need outside programs are skipped when those are missing. The same tests run on every push (see `.github/workflows/ci.yml`).

---

## License

MIT. See `LICENSE`. Third-party tools keep their own licences.
