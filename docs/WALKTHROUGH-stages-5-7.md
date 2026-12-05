# What was added in stages 5, 6 and 7 (read this before an interview)

You asked for the rest of the project, so most of this code was written for you. That means you must be able to explain it. This document says what each piece does, why it is built that way, and the questions to expect. Read the code next to it, and change something small in each file so that you know it is yours.

## The whole flow now

> **Since this was written:** the graph now goes inspect -> **coverage**, and `route_after_coverage` sends a fully tagged file straight to solve (keep), others to ocr or tag. After tag, `route_after_tag` sends files that had tags before to **carry_over** (keeps image descriptions, heading levels, title and language), then solve. See `src/pdfaccess/graph.py`.

```
inspect -> (ocr) -> tag -> metadata -> placeholders -> validate
        -> (repair loop back to metadata)  OR  describe_charts -> report
```

The new node `describe_charts` runs ONCE, after validation, just before the report. Reason: the repair loop can send the file back to `metadata` up to 3 times. If the slow model step sat inside that loop, it would call the model again each time. Writing alt text does not change whether a file passes PDF/UA, so running it last is safe.

## Stage 5: `describe_charts` (src/pdfaccess/nodes/describe_charts.py)

What it does, in order:
1. `placeholder_figures` lists the Figures that still carry our placeholder (your function).
2. `match_pictures` pairs them with the pictures `inspect` found (your function). Different counts on a page means no pairs there, and the page is reported.
3. For each pair: `crop_image` cuts out the picture, `ask_chart_data` asks the model for DATA, `describe()` writes the sentence, `set_figure_description` stores it with the label "AI-written description: " in front.
4. Everything that can go wrong keeps the honest placeholder and adds a line to the report:
   - Ollama not running or model missing: stop asking at once (`ModelUnavailable`), say how to install it.
   - The model answered with rubbish (`BadModelAnswer`) or the numbers are unusable (`describe` raises `ValueError`): that picture keeps its placeholder, and the page is listed.
   - A chart type we cannot write yet ("other"): kept, listed as unsupported.
5. At the end it rebuilds all `agent:chart-*` issues from scratch, so running twice never lists the same problem twice.

Switches: `--no-describe` skips the model completely, `--model` and `--host` choose the model and the Ollama address.

Interview questions
- Why does the model return numbers and not sentences? So the model cannot invent trends or conclusions. Our own code writes the sentence, and bad data is rejected before anything is written.
- Why label descriptions "AI-written"? A blind reader cannot see the chart to double check, so they must know a model produced the text and may be wrong.
- Why stop at the first `ModelUnavailable`? If Ollama is down, asking 40 more times only wastes minutes and gives 40 identical errors.
- Why is the node last? See "The whole flow now" above.

## OCR fix (src/pdfaccess/nodes/ocr.py and placeholders.py)

I tested OCR for the first time. It works: a photographed page with no text became real text, got tagged with headings, and passed veraPDF.

It exposed a problem: the scan picture itself stayed as a Figure saying "No description available yet", which is wrong, because the text on it was read. Now `ocr` records `ocr_pages`, and `placeholders` gives the Figure on those pages the label "Scanned picture of page N. Its text was read with OCR and follows in the document." and does not count it as missing a description.

Interview question: what does your agent do with scanned PDFs? It runs OCRmyPDF (free) when installed, otherwise it reports the scanned pages and does not pretend they are readable.

## Stage 4 finish: drawn charts (src/pdfaccess/pdf_images.py `find_drawn_charts`)

Some charts are not pictures: they are rectangles, slices and lines drawn inside the PDF. We cannot describe those in v1, but we must not hide them. The function guesses from shapes on the page: 3 or more filled rectangles of the same width and different heights (bars), 3 or more filled curves (pie slices), 5 or more slanted lines (a line chart). Tables use straight lines and equal-height rows, so they are not flagged. The pages are reported as "may hold a drawn chart". It is a guess and can be wrong both ways, which is why it only reports. The batch run counts how many pages it flags, so you will measure it.

## Stage 6: launcher (src/pdfaccess/launcher.py, cli.py, `__main__.py`)

- `python -m pdfaccess ...` now works (`__main__.py`).
- `pdfaccess install-right-click` adds "Make accessible" to the right-click menu of PDF files, for the current user only (registry key under HKEY_CURRENT_USER, so no administrator rights). On Windows 11 it is under "Show more options". `uninstall-right-click` removes it.
- The right-click command runs `pythonw -m pdfaccess fix "%1" --message-box`. `pythonw` has no console window. The student hears a short beep when it starts, and the result appears in a normal message box, which NVDA reads aloud.
- `pdfaccess check` says in plain sentences what is installed (tagger, Java, veraPDF, OCRmyPDF, Ollama and the model) and exits with 2 if a must-have is missing.
- `summarize(state)` builds the result sentences in one place, for both the terminal and the message box.

What I could NOT test: the real Windows registry and message box. The tests check the registry key and command with a fake registry. You must try it once on your PC.

Interview question: why a message box and not a console? The right-click run has no window, and message boxes are standard controls that screen readers announce reliably.

## Stage 7: measuring (src/pdfaccess/batch.py)

`pdfaccess batch <folder>` repairs every PDF in a folder (subfolders too, skipping files that end in "(accessible).pdf"), never stops on one bad file, and writes `results.csv` plus `summary.md` into `<folder>/accessible`.

The table counts from the REPAIRED FILES, not from what the agent claims: language set, title set, files with headings, tables with header cells, pictures with an AI description, placeholders left, pages skipped for safety, drawn-chart pages, scanned pages read with OCR, average time per file, and files that passed veraPDF.

This is the "published success table" promise. It only means something when you run it on real course PDFs.

## What is still open (needs you)

1. Run `python -m pytest tests -q` on your PC. Tests that need Java, veraPDF, OCRmyPDF or Tesseract are skipped when those are missing.
2. Install Ollama, run `ollama pull qwen3-vl:4b-instruct`, and try `pdfaccess fix some-pdf-with-a-chart.pdf`. I could only test with a fake Ollama server.
3. Try `pdfaccess install-right-click` and right-click a PDF.
4. Collect about 100 real course PDFs (your own courses, or openly licensed lecture notes) and run `pdfaccess batch <folder>`. That table is the portfolio centrepiece.
5. Known weak spots to expect: PDFs with fonts that are not embedded fail veraPDF (the check reports it, the agent cannot fix it), complex tables, charts that are drawn rather than pictures, and slow model runs on a CPU-only laptop.
6. Stage 8 (README, requirements.txt, GitHub, CI) is not started.
