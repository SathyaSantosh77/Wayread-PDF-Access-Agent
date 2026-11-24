# Success table: 29 open-licence course and government PDFs (measured 2026-11-24, in my sandbox)

Checked with veraPDF 1.28.2 (PDF/UA-1), OCR with OCRmyPDF/Tesseract, no chart model. Your PC may differ slightly.

| Category | Result |
|---|---|
| Opens, document language set | 29 of 29 |
| Document title shown | 29 of 29 |
| Tagged, marked as tagged | 29 of 29 |
| Headings found | 25 of 29 (3 scans and 1 worksheet have none) |
| Tables with header cells | 10 of 10 files that contain tables (37 tables) |
| Pictures with alt text (real or honest placeholder) | 1038 of 1038 |
| Scanned pages OCR'd | 36 of 36 |
| Whole file passes PDF/UA-1 in veraPDF | 24 of 29 |

Progress of "whole file passes": 4 -> 5 (CIDSet) -> 17 (fonts) -> 21 (Unicode, TeX names) -> 24 (this stage).

## The 5 files that still fail, one cause each
| File | Rule | What is wrong | Fixable? |
|---|---|---|---|
| DFO groundwater scan | 7.21.8-1 (28) | OCR text layer uses a font with no glyphs, so every character is ".notdef" | Not by us: it is the OCR engine's hidden-text font; a different OCR setting may help |
| Regression slides | 7.21.7-1 (60), 7.21.4.1-2 (27), 7.21.5-1 (27) | Symbol font control codes; a font lacking accent glyphs; widths that disagree | Partly; changing widths would shift the page layout |
| Gender infographic | 7.21.7-1 (34) | Icon glyphs named "g20" etc.: no meaning to map | Only by recognising the glyph shape (later, probabilistic stage) |
| Productivity paper | 7.21.7-1 (27) | Word equation fonts with meaningless glyph names | Same as above |
| Social trends 1998 | 7.21.4.1-1 (1) | ZapfDingbats not embedded; no free look-alike checked for licence | A decision for you |
