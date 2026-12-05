---
title: Wayread
emoji: 🧭
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: An agent that makes PDFs accessible, checked against PDF/UA
---

# Wayread

Wayread makes PDFs accessible. It adds the structure that screen readers and other assistive tools rely on
(headings, reading order, tables, language, title, readable scans), checks the result against the PDF/UA standard,
repairs what fails, and reports plainly what still needs a person.

**[How the agent works](https://sathya77-pdf-access-agent.hf.space/how-it-works)**: the agent graph, what each step
does and finds, and how data flows between the steps.

## What the agent does

1. **Inspect** the file and find scanned pages.
2. **Check the existing tags.** A file that is already fully tagged keeps its own tags and skips re-tagging.
3. **Read scans** with OCR, only when some pages are pictures of text.
4. **Tag** headings, lists, tables and reading order.
5. **Carry over** the original's real image descriptions, heading levels, title and language when tags are rebuilt.
6. **Solve:** set the language and title, give pictures without a real description an honest placeholder, and check
   the file against PDF/UA. A real description is never replaced by a placeholder.
7. **Repair** what the check found, then check again (at most 3 rounds).
8. **Describe charts** (desktop app): a local vision model reads only the numbers, Wayread's code writes the sentence
   and checks the numbers against those printed on the chart.
9. **Report** what was fixed and what still needs a person.

## This demo

- Upload a PDF (up to 25 MB and 50 pages) and watch each step of the agent as it runs.
- You get the repaired PDF and a plain-language report. Your original file is never changed.
- Files are deleted about ten minutes after the run.
- Charts get an honest placeholder here; the desktop app describes them with a local AI model.
