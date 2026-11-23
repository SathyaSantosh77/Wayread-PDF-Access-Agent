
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
