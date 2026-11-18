# Related work and what is novel in pdfaccess

Checked 2026-11-13. This is NOT a complete list of everything NVDA can do (NVDA's add-on store has hundreds of add-ons, and nobody can honestly promise 100%). It covers the tools I could actually read that touch the same problem: screen reader add-ons, NVDA's own features, and PDF remediation tools. Items marked (summary) rest on a model summary of a long page; verify before quoting them in an interview.

## 1. What NVDA itself does (the reader, not a fixer)

- NVDA reads PDFs through a viewer (Adobe Reader, Edge, etc.) using the PDF's tags. If the PDF has no tags or bad tags, NVDA reads badly. NVDA reads the file; it never repairs it. (NV Access post: https://www.nvaccess.org/post/in-process-10th-june-2026/)
- Built-in OCR of what is on screen (Windows OCR). NVDA 2026.1 added "say all" after OCR succeeds and a browse-mode highlighter for OCR results.
- No built-in AI image or chart description in the posts I read.
- The PDF Association page about funding NVDA's PDF/UA support is dated 2012 and says support is "forthcoming". It tells us nothing about the present.

## 2. NVDA add-ons that touch our problem

| Add-on | What it does | Writes into the PDF? | Charts | Cost / needs |
|---|---|---|---|---|
| AI Content Describer (cartertemm) | Describes focused object, screen, or clipboard image on a key press, speaks the answer | No | Yes, free-text answers from a vision model | Many providers; Ollama and llama.cpp listed as "unstable"; Pollinations free default described as buggy |
| Vision Assistant Pro (Gemini) | Object/full-screen description, Document QA for PDF/TIFF/text (ask questions, summarise), PDF reader with OCR | No (output goes to the user) | Yes, via a follow-up question like "describe the chart in detail" | Free add-on, but needs the user's own Google Gemini key and an internet connection; users report quota errors |
| NAO (NVDA Advanced OCR) | OCR of image/PDF files selected in Explorer, shown in a text window | No | No | Free, Windows OCR |
| CloudVision | Describes JPG/PNG/GIF, OCR, QR codes | No | Not mentioned | Author says PDF not supported (too slow); costs and services not stated on the page |
| Lion Live OCR | Continuous OCR reading, aimed at subtitles | No | No | Free |

None of the pages shows an NVDA add-on writing anything into a PDF. They output speech or a text window, for that one user, in that moment.

## 3. PDF remediation tools (the ones that fix the file)

IMPORTANT: two open-source projects overlap strongly with our pipeline. My earlier gap research missed them. Santosh should know them by name for interviews.

| Tool | What it does | Local / free | Charts | Validation |
|---|---|---|---|---|
| pdf-a11y 2.10.0 (PyPI) | Pipeline to PDF/UA-1 and WCAG 2.2: local opendataloader tagging, alt text via local OpenAI-compatible server (Ollama, llama.cpp, etc.), language, title, XMP flags | Yes, Apache-2.0, local by default | No chart-specific method described | Yes, veraPDF gate and reports |
| accesspdf 1.2.1 (PyPI) | Fixes structure, headings, tables, tags, language; drafts alt text with a vision model (Ollama/llava, Gemini, paid APIs) that a human reviews; CLI and browser UI | Yes, Apache-2.0 | Drafts bar chart text, but warns descriptions "can be wrong or misleading, especially for charts" and need review | No validator named |
| PDF Remediator (UCSD) | Assisted first pass plus checklist of manual steps; optional veraPDF | Mostly in the browser | Charts listed as a manual task | Optional veraPDF |
| Commercial: JamA11y, Equidox, CommonLook, Grackle, PREP, Sensus, Blackboard Ally | Paid remediation for institutions | No | Not verified | Not verified |

## 4. What is NOT novel in our project

- Tagging with opendataloader, setting language/title/PDF/UA flags, running veraPDF, a repair loop, a CLI. pdf-a11y already does all of this, locally and free.
- Using a local vision model through Ollama to write alt text. accesspdf and pdf-a11y both do this.
- Describing a chart for a blind user on demand. NVDA add-ons already do it.
- "Free and local" by itself. Not a differentiator any more.

## 5. What is genuinely different (and defensible)

These are differences in approach. I have not found them in the tools above, but I read only the pages listed, so say "in the tools I reviewed" and not "nobody does this".

1. **Chart descriptions built from structured data, sentences written by code.** The model returns only chart type and numbers. Our own code writes the sentence, with no trend or relationship words, and a failed sanity check falls back to a placeholder. The tools above let a vision model write free text and rely on human review, and accesspdf says so openly. This is the strongest and most explainable idea in the project.
2. **Honest placeholders and no silent failures as a design rule.** A picture the agent cannot describe safely keeps a visible placeholder, and the report lists it. The mismatch rule (pair pictures and Figures only when the counts match, otherwise skip and report the page) is the same idea applied to matching.
3. **The blind student as the operator.** The tools above are built for staff, institutions, or sighted developers (Docker app, YAML review files, a browser UI). Our design is: the student picks the file, runs it by keyboard, and gets plain-language messages that a screen reader can read.
4. **A measured per-category success table** on about 100 real course PDFs, published. None of the pages I read publishes this. Stage 7 is what turns this from a claim into evidence.
5. **A planned bridge to NVDA** (describe this chart on demand) that reuses the same structured-data pipeline instead of free-text.

## 6. How to say it in an interview

"There are good open-source PDF remediators, like pdf-a11y and accesspdf, and NVDA add-ons that describe images on demand. I built on the same free parts, but I focused on two gaps: chart descriptions that come from extracted numbers and are written by code, so the model cannot invent sentences, and an agent that never fails silently. I also measured how well it works on real course PDFs."

## 7. What to do about this

- Add a "Related work" section to the README that names pdf-a11y, accesspdf, AI Content Describer and Vision Assistant Pro, and says honestly where we differ.
- Do not claim the pipeline itself is new. Claim the chart method, the safety rules, the student focus and the measured results.
- Consider testing pdf-a11y and accesspdf on the same 100 PDFs in stage 7, as baselines. That would turn "related work" into a comparison, which is the strongest portfolio piece. (Only with Santosh's OK, since it means installing them.)

## Sources

- https://github.com/cartertemm/AI-content-describer
- https://www.applevis.com/comment/200348 and https://groups.google.com/g/nabhelpline/c/JaskYIS44YI (Vision Assistant Pro)
- https://nvda.ru/uploads/base/NAO/doc/en/readme.html
- https://nvda.ru/uploads/base/CloudVision/doc/en/readme.html
- https://www.nvaccess.org/post/in-process-10th-june-2026/
- https://pdfa.org/nvda-goes-pdfua-the-pdf-association-steps-up-to-fund-development-of-the-worlds-first-pdfua-conforming-screen-reader/ (dated 2012)
- https://pypi.org/project/accesspdf
- https://pypi.org/project/pdf-a11y/
- https://pdfremediator.apps.ucsd.edu/about
- https://www.jamworks.com/news/best-pdf-remediation-tools-for-higher-education-2026 (vendor-written)
- https://afb.org/blog/entry/accessworld-classics-editors-list-essential-nvda-addons (2023)
