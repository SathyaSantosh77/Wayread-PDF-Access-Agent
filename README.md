# pdfaccess

> DRAFT. Lines marked [CHECK] need you to confirm or re-measure them before this goes public. Delete this note when done.

A free, local, open-source agent that makes PDFs readable for blind and low-vision people. It runs on your own computer, never overwrites the original, and says plainly what it fixed and what still needs a person.

It is built around one person: a blind student who opens a course PDF with a screen reader such as NVDA. It is not legal advice and does not claim ADA, WCAG or PDF/UA compliance for a file. It reports what it checked.

## What it does

Pick a PDF (a window, drag and drop, or the command line). The agent saves a repaired copy next to it and writes a plain-language report.

1. **Structure.** Adds headings, reading order and tables with the open-source tagger opendataloader-pdf.
2. **Document settings.** Sets the language, the title and the flags screen readers need.
3. **Scans.** Reads scanned pages with OCR (OCRmyPDF and Tesseract) when they are installed.
4. **Pictures.** A picture it cannot describe safely keeps an honest placeholder ("Image on page 3. No description available yet.") and is listed in the report. A local AI model (Ollama) can describe charts.
5. **Tables that are pictures.** Read by code and written back as a real table (see below).
6. **Check.** Validates against PDF/UA-1 with veraPDF and repairs what it can, in a loop.

## Design choices (the interesting part)

- **The model never writes the final sentence.** For charts, a local vision model only returns the chart type and the numbers it reads. Our own code writes the sentence, with no trend or interpretation words. If the numbers fail a sanity check, the chart keeps its placeholder.
- **Tables are read by code, not guessed by a model.** A model is used only to say "this picture is a table". The grid comes from the ruling lines, the words from Tesseract, so no word can be invented. The result is written as invisible text tagged Table, TR, TH, TD, so NVDA reads it cell by cell. If the grid is unclear or a word is uncertain, the placeholder stays and the report says why.
- **No silent failures.** Every skipped or uncertain step appears in the report.
- **The original is never changed.** If the repaired file is open in a reader, the copy is saved under a new number.
- **Free and private.** Everything runs locally. Nothing is uploaded.

## Install

You need Python 3.10+ and Java 11 or newer (Temurin 21 works; Java 8 does not).

    pip install -r requirements.txt     # or: pip install -e ".[gui]" for the window

Optional programs, each making the agent do more (run `python -m pdfaccess check` to see what it finds):

| Program | Needed for |
|---|---|
| veraPDF | checking the result against PDF/UA |
| Tesseract, OCRmyPDF, Ghostscript | scanned pages and table pictures |
| Ollama and a vision model, for example `qwen2.5vl:7b` | chart and table pictures |

## Use

    python -m pdfaccess fix "file.pdf"        # one file
    python -m pdfaccess gui                   # the window
    python -m pdfaccess tree "file (accessible).pdf"   # print the structure tree to check by hand
    python -m pdfaccess check                 # what is installed

## Results [CHECK: re-run the batch with the final code and paste the real table]

Measured on 29 openly licensed PDFs (MIT OpenCourseWare, Government of Canada publications, Statistics Canada). The files are not in this repository; see `sample-pdfs/SOURCES.md`.

| What | Result | Date |
|---|---|---|
| Language and title set | 29 of 29 | 2026-11-15 [CHECK] |
| Headings found | 28 of 29 | 2026-11-15 [CHECK] |
| Tables structured | 37 of 37 | 2026-11-15 [CHECK] |
| Scanned pages read with OCR | 36 of 36 | 2026-11-15 [CHECK] |
| Pass full PDF/UA-1 check | 2 of 29 | 2026-11-15 [CHECK] |

The PDF/UA number is low, and that is reported honestly. The main causes are fonts not stored inside the file, characters with no Unicode text, and one font-table rule that the agent can fix but does not yet. Table pictures read by the new grid reader have not been measured on the whole set yet [CHECK].

## Listening test

[CHECK: write 3 to 5 sentences from your own NVDA test. For example: on a course PDF the original was unclear about whether a line was a heading or a list item, and after the agent every heading and list was announced correctly. Add what you fixed after listening: an Acrobat error from a damaged colour table, a table picture read as rows and columns, a long description that wrapped.]

## Related work

This project is not the first open-source PDF remediator, and the plain pipeline (tag, set language, validate with veraPDF, use a local model for alt text) is not new.

- **pdf-a11y** and **accesspdf**: free, local tools that tag PDFs and draft alt text with local vision models.
- **NVDA add-ons** such as AI Content Describer and Vision Assistant Pro describe an image on demand. They speak to one user and do not change the file.
- **Commercial services** (for example CommonLook, Equidox, Grackle) fix files for institutions at a cost.

What is different here, in the tools reviewed: chart descriptions built from extracted data and written by code, tables read by code rather than guessed, honest placeholders and no silent failures, a blind student as the person who runs it, and a published results table. Details and sources: `docs/related-work-and-novelty.md`.

## Limits

- Tables without ruling lines are not read as real tables yet.
- Table pictures with non-Latin text keep a placeholder.
- Drawings and arrows inside tables are listed in the report, not described.
- Math is not handled yet (planned: MathML).
- Charts described by a small local model can be wrong. They are marked as AI-written inside the file and the report asks for a check.
- Full PDF/UA compliance is not guaranteed. The report says what the checker found.

## Tests

    pip install pytest reportlab
    python -m pytest tests -q

## CI/CD (GitHub Actions)

Two workflows live in `.github/workflows/`:

| Workflow | Runs when | What it does |
|---|---|---|
| `ci.yml` (CI) | every push and pull request | On a clean Windows machine: installs Python 3.13, Java 21 and the agent, then runs the tests. A red ✗ means do not merge. |
| `release.yml` (CD) | a version tag such as `v0.1.0` is pushed | Runs the tests, builds `PDFAccess.exe` with `packaging\build_exe.bat`, zips it and publishes it as a GitHub Release with notes made from the commits. |

Tests that need veraPDF, Tesseract or OCRmyPDF are skipped on GitHub's machine, because those programs are not installed there.

Everyday flow: make a branch, push it, wait for the green tick, open a pull request, merge into `main`.

To publish a new version:

    git switch main
    git pull
    git tag v0.1.0
    git push origin v0.1.0

The zip appears under Releases a few minutes later. Use a new number each time (`v0.1.1`, `v0.2.0`).

## License

MIT. See LICENSE. Third-party tools keep their own licenses.
