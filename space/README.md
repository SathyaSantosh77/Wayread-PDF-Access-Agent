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

## This demo

- Upload a PDF (up to 25 MB and 50 pages) and watch each step of the agent as it runs.
- You get the repaired PDF and a plain-language report. Your original file is never changed.
- Files are deleted about ten minutes after the run.
- Charts get an honest placeholder here; the desktop version describes them with a local AI model.
