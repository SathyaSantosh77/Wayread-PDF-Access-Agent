## Version 0.3.0 (2026-12-26)
- One installer, Wayread-Setup-0.3.0.exe, sets up everything: the program with its own Java and veraPDF, and Tesseract, Ollama and the chart model, downloaded from their own sites during setup. No administrator rights needed. Setup says so when the PC has little memory for the chart model.
- Scanned pages are read inside the program (OCRmyPDF is built in), so OCR no longer needs a separate install.
- Tagging works again: opendataloader-pdf 2.6.0 removed the tagged PDF output, so Wayread stays on 2.5, and the program always uses its own copy.
- The chart model name is kept in the settings, ready for choosing a model that fits the PC.
- The licence notices list every part the program and the installer ship with.


## Version 0.2.0 (2026-12-26)
- Charts: each chart picture has one short line ("Bar chart: Sales growth. Details follow."), and the full description follows it as a paragraph, so a screen reader says "graphic" once instead of before every line. Bar charts with more than 8 values get a short description: the groups and series by name, then the highest and lowest. Descriptions start with the model's overview, say the unit named in the axis title, say pie percentages as printed, and say "around" for values a little off the printed numbers.
- Charts are read from the picture's own stored pixels instead of a re-drawn copy (513 to 580 of 690 values right on 50 ChartQA charts).
- Big chart pictures get more model room automatically instead of failing. The model is unloaded every 10 charts and at the end of each document, so its memory no longer keeps growing.
- Window program: "Read here" opens the repaired PDF in the Edge browser, which has Read aloud. The "Open in my PDF reader" button is removed.
- A failed chart no longer stops the others; each failure gets an error id stored in a small database.
- PDF/UA fixes: links, form fields, skipped heading levels, embedded fonts and glyph widths, embedded files, hidden layers, uneven table rows, drawings and artifacts.
- On 213 test PDFs: 206 pass the PDF/UA check (85 before these changes).


## New default chart model: qwen3-vl:4b-instruct (2026-12-05)
- The default vision model is now `qwen3-vl:4b-instruct` (3.3 GB download) instead of `qwen2.5vl:7b` (6.0 GB). One setting, `DEFAULT_MODEL` in `chart_model.py`, is used by the program, `pdfaccess check`, the window and `--model`'s help.
- Measured on the same 50 ChartQA charts with the same code: 48/50 described (7B: 49/50), 86.8% of values within 5% (7B: 85.3%), 25 charts verified against printed numbers (7B: 26), median 9.9 s per chart (7B: 11.4 s), 3.6 GB memory while loaded (7B: 5.4 GB). Two runs gave identical results.
- Any other Ollama vision model can still be chosen with `--model`, for example `--model qwen2.5vl:7b`.
- Pie writer: values that add up to 97 to 103 (or that the model marked "%") are said exactly as printed (68%, not 69.4%); other counts are still turned into shares. A slice whose label is only a number ("75%") is said by its value alone ("There are 3 slices: 75%, 22%, 4%."), without the largest/smallest sentences.
- Sentences: empty or wrong axis titles ("The vertical axis is .", "The horizontal axis is 2000.") are no longer spoken.


## Tesseract is looked for in more places (2026-11-17)
- On a real run the table was refused with "Tesseract is not installed" because the Windows installer does not always add Tesseract to PATH.
- `find_tesseract()` now tries PATH, then the TESSERACT_CMD setting, then the usual Windows install folders. `python -m pdfaccess check` now reports whether Tesseract was found.

## Cleaner table text and tree view (2026-11-17)
- "[drawing or symbol]" is no longer written into a table description (it confused listeners). A table with a drawing or arrow now adds a line to the report instead (issue id agent:chart-table-drawings-<page>), so a person still knows something is not described.
- `python -m pdfaccess tree` no longer prints the "Document" root line.
- Open: NVDA stopping in the middle of a sentence in the reader. Not reproduced or fixed yet; next step is NVDA's Speech Viewer to see what NVDA was told to say.

## Simpler window text (2026-11-17)
- The main button is now just "Choose a PDF" (Alt+C). The save-folder box is empty until a folder is chosen; before, it said "Next to the original file".

## Table pictures become real tables (2026-11-17)
- Problem: a long image description is read as one paragraph, which the viewer breaks into many screen lines ("graphic" at the start of each), so a screen reader seems to stop in the middle of a sentence.
- New `table_layer.py`: for a table picture read by `table_grid.py`, the words of every cell are added as INVISIBLE text (text rendering mode 3) at the cell's place and tagged as Table > TR > TH/TD, right after the picture's Figure. The Figure keeps a short description ("Picture of a table titled ... The table follows as text."). The page looks the same.
- Everything is checked before anything is changed (page rotation, crop box, drawing instructions, parent tree, characters the font can hold). If any check fails the file is not touched and the long description is used instead; the report says why.
- Because the file changes after the PDF/UA check, it is checked again whenever a real table was added, and the report says so.
- `python -m pdfaccess tree` shows each cell's text.
- Known limits: tables without ruling lines, rotated pages, text outside the Latin-1 letters, and fonts: the invisible text uses the standard Helvetica font, which is not stored in the file, so a veraPDF font rule may now fail on files that passed before. The re-check will say.

## Shorter picture description, title as caption (2026-11-17)
- After the first real NVDA test of a real table (it read "table with 4 rows and 9 columns" and each cell correctly), the picture's description still wrapped onto a second line. It is now "Picture of the table that follows." and the title is the table's Caption (read by NVDA as part of the table). The caption is skipped when the same title is already real text on the page.

## Empty table cells are merged into one wide cell (2026-11-17)
- NVDA read every empty cell with its column name. Now a run of empty body cells is one cell with ColSpan, so NVDA says "blank" once per run. Rows still cover every column, so the table stays regular for PDF/UA. The first column and the header row are never merged.

## A repaired copy that is open in a reader no longer stops the run (2026-11-17)
- Windows refuses to replace a file that is open in a PDF reader (PermissionError 13). The repaired copy is now saved as "(accessible 2).pdf", "(accessible 3).pdf" and so on, and the report says why. The report file gets the same number.

## 2026-11-21: first fixer, CIDSet (veraPDF rule 7.21.4.2-2)
- New package `src/pdfaccess/fixers/`, with `cidset.py`: `remove_bad_cidsets(path)` deletes the optional /CIDSet entry from every font description and returns how many it removed. It saves the file only if something was removed.
- Why delete and not rebuild: the entry is optional, so no entry means nothing can be wrong. Measured on the 29 sample PDFs, rule 7.21.4.2-2 stopped failing everywhere.
- New tests: `tests/test_cidset.py` (4 tests, builds its own PDF). On a real tagged file with 12 CIDSets, the function removed 12 and veraPDF no longer reported 7.21.4.2-2.
- Not connected to the repair loop yet. That is the next step.

## CIDSet fixer connected to the repair loop (2026-11-22)
- New `fixers/registry.py`: a table of veraPDF rule id -> (name, fixer function). Adding a fixer is one line.
- New node `nodes/apply_fixers.py`: for each failing rule that has a fixer, copies the file, runs the fixer, and puts the copy back if the fixer raises an error or leaves a file that cannot be opened. Writes a developer-log note.
- `validate.py`: a rule is "fixable" if the metadata step or the registry can repair it. Added a plain description for 7.21.4.2-2.
- `graph.py`: the repair edge now goes validate -> apply_fixers -> metadata -> placeholders -> validate. New tests in `tests/test_apply_fixers.py` and one more in `tests/test_validate_parse.py`.
- Measured on the 29 sample PDFs: rule 7.21.4.2-2 no longer fails on any file (it failed on 8). Files passing PDF/UA went from 4 to 5. No file got worse. Other font rules still block most files.

## Second fixer, Unicode map (veraPDF rule 7.21.7-1) (2026-11-23)
- New `fixers/unicode_map.py`: `add_missing_unicode_maps(path)` writes a /ToUnicode map for fonts that lack one, and fills the gaps in maps that are incomplete. Existing entries are never changed. Returns how many fonts it fixed.
- Where the characters come from, in order: the PDF's own encoding (WinAnsi, MacRoman, Standard, plus /Differences glyph names through the Adobe Glyph List); the built-in encoding of an embedded Type 1 or CFF font; the embedded font's own tables (TrueType cmap and glyph names, which also handles Identity-H fonts). If none gives an answer the code is left out. We never invent characters.
- Left alone: Type 3 fonts, CID-keyed CFF fonts, meaningless glyph names (g183, gid00134), TeX math fonts, Symbol control codes, subset TrueType fonts with no cmap and no names.
- `registry.py`: one new line for "7.21.7-1". The repair loop, backup and undo from the CIDSet stage work unchanged.
- New tests: `tests/test_unicode_map.py` (7 tests, builds its own PDFs). Whole suite in my sandbox: 197 passed, 7 skipped.
- Measured on the 29 sample PDFs with veraPDF and OCR: failing checks for rule 7.21.7-1 went from 6761 to 253, and files failing it from 9 to 7. Files passing PDF/UA stayed at 5, because those files still fail other font rules. No file got worse.
- `pyproject.toml`: added `fonttools` to the dependencies. The fixer imports it, and the Hugging Face Space installs from this file.

## Third fixer, embed missing fonts (veraPDF rule 7.21.4.1-1) (2026-11-23)
- New `fixers/embed_fonts.py`: `embed_standard_fonts(path)` puts a free font inside the file for fonts that are only a name.
- Step 1, exact look-alikes with identical letter widths, so nothing on the page moves: Helvetica and Arial use Liberation Sans, Times and Times New Roman use Liberation Serif, Courier and Courier New use Liberation Mono.
- Step 2, closest free font for everything else (Verdana, Arial Black, Garamond, Trajan, Univers...): DejaVu Sans, DejaVu Serif for serif faces, Liberation Mono for typewriter faces. Letters are a little wider or narrower, so the width list is rewritten from the new font and letter spacing shifts slightly. Replacements are not written to the developer log (Santosh's decision, 2026-11-23). Symbol fonts (ZapfDingbats, Symbol, Wingdings) are left alone and logged, because a text font cannot stand in for their characters. CID fonts are not handled.
- Per font it: works out the character for each code (shared with the Unicode fixer), cuts the free font down to the characters needed, embeds it as a TrueType font with a font description, writes a clean encoding (WinAnsi or MacRoman plus a /Differences list), and writes the width list from the embedded font so rule 7.21.5-1 agrees. Codes that stand for no character become a blank space.
- Fonts with the same look-alike and the same encoding share one embedded font program. veraPDF remembers glyph widths per font program, so fonts with different encodings must not share one (found by measuring: sharing broke rule 7.21.5-1).
- New folder `src/pdfaccess/fonts/` with 12 Liberation and 8 DejaVu font files and their licences (SIL Open Font License, Bitstream Vera licence). `pyproject.toml` ships them as package data.
- `fixers/unicode_map.py`: a /Differences name with no meaning (such as .notdef) now blanks the code instead of keeping the base character. `nodes/apply_fixers.py`: a fixer may return (count, notes) so it can add its own lines to the developer log.
- `registry.py`: one new line for "7.21.4.1-1". The repair loop runs it before the Unicode fixer (rule ids are processed in order).
- New tests: `tests/test_embed_fonts.py` (9 tests), one more in `tests/test_unicode_map.py`, and `tests/test_validate_parse.py` now treats 7.21.4.1-1 as fixable.
- `pyproject.toml`: `fonttools` added to the dependencies earlier (the Space installs from this file).
- Measured on the 29 sample PDFs with veraPDF and OCR: files passing PDF/UA went from 5 (before this step) to 13 with step 1 and to 17 with step 2. No file got worse. Files failing 7.21.4.1-1 went from 16 to 1. Extracted text is unchanged on the files checked, except one where an em dash that was read as a wrong letter is now read correctly. Files grow by roughly 15 to 60 KB each.

## Unicode map: TeX math names, blank glyphs, Type 1 reading (veraPDF rule 7.21.7-1) (2026-11-23)
- New `fixers/tex_names.py`: a table of TeX math glyph names with their characters (big sum, integral, product signs, bracket and brace pieces, wide accents, Computer Modern and AMS symbols). `_name_to_text` also reduces a bigger bracket size ("parenleftbigg", "Bigg") to the base bracket. Names that carry no meaning ("g183", "gid00134", "C12", ".notdef") still map to nothing.
- Glyph names that stand for a blank ("CR", "LF", "NUL") map to a space.
- A TeX math extension font whose glyphs are named "C12" and so on is read through the standard CMEX10 layout (codes 0 to 31) when its name identifies it.
- Bug fix: the built-in encoding of a PDF-embedded Type 1 font was never read, because fontTools stopped at a missing trailer and the error was swallowed. It is now read directly from the readable start of the font program ("dup 12 /vextendsingle put" lines, or "StandardEncoding"). This also affects every other Type 1 font.
- Existing maps: an entry holding U+FFFD ("unknown character") is replaced only when we can work out the real character; otherwise it stays. Found because dropping them made rule 7.21.7-2 fail on the biology lecture notes.
- `fixers/embed_fonts.py`: a code whose glyph name is not a standard Adobe name now gets "space" (for a blank) or a "uniXXXX" name in the encoding of the replacement font. Found because writing "CR" made rule 7.21.6-2 fail on the egg marketing report.
- New tests in `tests/test_unicode_map.py` (5 more) and `tests/test_embed_fonts.py` unchanged in count. Sandbox: 35 passed in my test folder.
- Measured on the 29 sample PDFs with veraPDF and OCR: files passing PDF/UA went from 17 to 21 (parliament bill, egg marketing report, statistics notes chapter 2, linear algebra zoom notes). No file got worse and no new rule failed. Failing checks for rule 7.21.7-1 went from 282 to 121. Still failing: gender infographic (icon glyphs with meaningless names), productivity paper, regression slides, and others on other rules.

## Remaining small PDF/UA rules, group 1 (2026-11-24)
- New `fixers/small_fixes.py` with three one-entry fixers: `name_unnamed_layer_configs` (rule 7.10-1, gives a layer configuration the name "Default" or "Configuration N"), `remove_bad_charsets` (rule 7.21.4.2-1, deletes the optional /CharSet list of embedded Type 1 fonts, including FontFile3), `add_identity_cid_to_gid_map` (rule 7.21.3.2-1, writes the default "Identity" map that the standard already assumes).
- New `fixers/control_codes.py` (rules 7.21.8-1 and 7.21.4.1-2): in an embedded, non-symbolic TrueType font, the codes 0 to 31 that the encoding does not name (tab, line feed, carriage return used as spacing) are named "space" and get the width of a space. Needs a space glyph in the font. Symbolic fonts are never touched.
- `nodes/metadata.py`: `_wrap_xmp` now also repairs two producer faults that made validators skip the XMP packet: a missing `<x:xmpmeta>` wrapper, and a Description tag with both `about=""` and `rdf:about=""`. Fixes rules 5-1 and 7.1-9 on the productivity paper.
- `fixers/embed_fonts.py`: the replacement font now covers codes 0 to 255, not only the document's width list (social trends 1998 used code 9).
- `registry.py`: six new lines. `validate.py`: plain descriptions for the new rules, and 7.21.8-1 is no longer "unfixable" in the tests.
- New tests: `tests/test_small_fixes.py` (9 tests). Sandbox: 43 passed.
- Measured on the 29 sample PDFs with veraPDF and OCR: files passing PDF/UA went from 21 to 24 (biology lecture 5 notes, intro Python problem set 1, care workers infographic). No file got worse and no new rule failed.
- Not fixable by this approach, and why: the DFO scan (OCR text layer font has no glyphs, 28 uses of ".notdef"); regression slides (symbol font control codes, a font that lacks accent glyphs, widths that would shift the layout); gender infographic and productivity paper equations (glyph names such as "g20" carry no meaning, so the character would have to be guessed); ZapfDingbats (no free look-alike checked for licence yet).

## README, CI and requirements (2026-11-24)
- `README.md` rewritten in the style of a portfolio project page: pitch, pipeline picture, results table (24 of 29 files pass PDF/UA-1), design choices, related work (pdf-a11y, accesspdf, OpenDataLoader, NVDA add-ons), install, tech stack, project structure.
- `requirements.txt`: added `fonttools`.
- CI badge added to the top of the README. The workflow itself (`.github/workflows/ci.yml`, Windows, Python 3.13, Java 21, pytest) was written by Santosh and merged separately. It does not run veraPDF, OCR or Ollama.

## README, CHANGELOG update with Github Actions (2026-11-26)
"Added GitHub Actions CI (tests on every push and PR) and a release workflow that builds PDFAccess.exe on version tags. First release: v0.1.0."
