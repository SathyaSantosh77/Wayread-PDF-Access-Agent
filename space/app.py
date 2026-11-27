"""The web page for the Wayread demo (Hugging Face Space). Wayread is the public name of the pdfaccess package.

It is a thin wrapper: the upload goes into the same cli.run() that the desktop window and the command line use.
No new repair logic lives here. This page adds two things the desktop app does not need:
  1. limits on file size and page count, because a free shared computer is small;
  2. deleting the files soon after the run.
Chart descriptions are switched off here: they need a vision model (Ollama), and the free machine has no GPU.
"""
import os
import shutil
import tempfile
import time

import gradio as gr
from pypdf import PdfReader

from pdfaccess import cli

MAX_MB = 25
MAX_PAGES = 50
KEEP_SECONDS = 600            # uploads and results are deleted this long after the run

HERO = """
<div class="pa-hero">
  <p class="pa-eyebrow">Free PDF accessibility agent</p>
  <h1>Wayread</h1>
  <p class="pa-tagline">Make any PDF readable with a screen reader.</p>
  <p class="pa-what">Wayread is an agent that checks its own work. Upload a PDF and it adds headings, reading order, tables,
  language and title, and reads scanned pages. It then checks the result against the PDF/UA standard, repairs what it can,
  and tries again. You get the repaired copy and a plain-language report of what was fixed and what still needs a person.</p>
  <ul class="pa-chips" aria-label="What it fixes">
    <li>Headings and reading order</li><li>Tables</li><li>Scanned pages</li><li>Language and title</li><li>PDF/UA check</li>
  </ul>
</div>
"""

STEPS = """
<ol class="pa-steps" aria-label="How it works">
  <li><span class="pa-num" aria-hidden="true">1</span><strong>Choose a PDF</strong><span>Up to %d MB and %d pages.</span></li>
  <li><span class="pa-num" aria-hidden="true">2</span><strong>Make it accessible</strong><span>It takes from a few seconds to a few minutes.</span></li>
  <li><span class="pa-num" aria-hidden="true">3</span><strong>Download the result</strong><span>The repaired PDF and a plain-language report.</span></li>
</ol>
""" % (MAX_MB, MAX_PAGES)

THEME = gr.themes.Base(primary_hue="indigo", secondary_hue="violet", neutral_hue="slate", radius_size="lg",
                       font=[gr.themes.GoogleFont("Inter"), "system-ui", "sans-serif"])

CSS = """
.gradio-container { max-width: 880px !important; margin: 0 auto !important; }
.pa-hero { text-align: center; padding: 2.5rem 1rem 1.5rem; }
.pa-eyebrow { display: inline-block; margin: 0 0 .75rem; padding: .25rem .8rem; border-radius: 999px; font-size: .8rem;
  font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: var(--primary-700);
  background: color-mix(in srgb, var(--primary-500) 14%, transparent); }
.dark .pa-eyebrow { color: var(--primary-200); }
.pa-hero h1 { margin: 0; font-size: clamp(2.4rem, 7vw, 3.6rem); font-weight: 800; letter-spacing: -.03em; line-height: 1.05;
  color: var(--primary-600); }
.dark .pa-hero h1 { color: var(--primary-300); }
.pa-tagline { margin: .6rem 0 0; font-size: clamp(1.1rem, 3vw, 1.4rem); font-weight: 600; color: var(--body-text-color); }
.pa-what { max-width: 40rem; margin: 1rem auto 0; line-height: 1.6; color: var(--neutral-700); }
.dark .pa-what, .dark .pa-steps span:last-child { color: var(--neutral-300); }
.pa-chips { display: flex; flex-wrap: wrap; justify-content: center; gap: .5rem; list-style: none; margin: 1.25rem 0 0; padding: 0; }
.pa-chips li { padding: .35rem .85rem; border-radius: 999px; font-size: .88rem; font-weight: 500;
  color: var(--body-text-color); background: var(--background-fill-secondary); border: 1px solid var(--border-color-primary); }
.pa-steps { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: .85rem; list-style: none; margin: .5rem 0 1rem; padding: 0; }
.pa-steps li { display: flex; flex-direction: column; gap: .3rem; padding: 1rem; border-radius: 14px;
  background: var(--background-fill-secondary); border: 1px solid var(--border-color-primary); }
.pa-steps strong { color: var(--body-text-color); }
.pa-steps span:last-child { font-size: .9rem; color: var(--neutral-700); }
.pa-num { display: inline-flex; align-items: center; justify-content: center; width: 1.9rem; height: 1.9rem; border-radius: 50%;
  font-weight: 700; color: #fff; background: linear-gradient(135deg, var(--primary-500), var(--secondary-500)); }
.pa-drop { border-radius: 16px !important; }
.pa-go { min-height: 3.4rem; font-size: 1.1rem !important; font-weight: 700 !important; border: 0 !important;
  background: linear-gradient(135deg, var(--primary-600), var(--secondary-600)) !important; color: #fff !important;
  box-shadow: 0 8px 22px -10px var(--primary-600); transition: transform .15s ease, box-shadow .15s ease; }
.pa-go:hover { transform: translateY(-1px); box-shadow: 0 12px 26px -10px var(--primary-600); }
.pa-go:focus-visible, .pa-drop:focus-within { outline: 3px solid var(--primary-400); outline-offset: 3px; }
@media (prefers-reduced-motion: reduce) { .pa-go { transition: none; } .pa-go:hover { transform: none; } }
"""


def _clean_old(root):
    """Remove run folders older than KEEP_SECONDS. Runs on each new upload, so nothing lingers for long."""
    now = time.time()
    for name in os.listdir(root):
        path = os.path.join(root, name)
        if os.path.isdir(path) and now - os.path.getmtime(path) > KEEP_SECONDS:
            shutil.rmtree(path, ignore_errors=True)


def check_size(path):
    """Return a plain sentence saying why the file is refused, or '' when it is fine."""
    if os.path.getsize(path) > MAX_MB * 1024 * 1024:
        return f"This file is larger than {MAX_MB} MB, so the demo cannot take it. The desktop version has no size limit."
    try:
        pages = len(PdfReader(path).pages)
    except Exception:
        return "This file could not be opened as a PDF. It may be damaged or password protected."
    if pages > MAX_PAGES:
        return f"This file has {pages} pages. The demo takes up to {MAX_PAGES}. The desktop version has no page limit."
    return ""


RUNS = os.path.join(tempfile.gettempdir(), "pdfaccess_runs")


def fix(upload, progress=gr.Progress()):
    """Repair one upload. Return (status sentences, report text, repaired file, report file)."""
    if not upload:
        return "Please choose a PDF first.", "", None, None
    os.makedirs(RUNS, exist_ok=True)
    _clean_old(RUNS)
    problem = check_size(upload)
    if problem:
        return problem, "", None, None
    folder = tempfile.mkdtemp(dir=RUNS)
    name = os.path.basename(upload)
    source = os.path.join(folder, name if name.lower().endswith(".pdf") else name + ".pdf")
    shutil.copyfile(upload, source)
    try:
        state = cli.run(source, out_dir=os.path.join(folder, "out"), describe=False,
                        progress=lambda step, text: progress((min(step, cli.STEP_COUNT), cli.STEP_COUNT), desc=text))
    except Exception as error:                    # never fail silently: say what happened, in plain words
        return f"Something went wrong, and no repaired file was made. {error}", "", None, None
    lines, _ = cli.summarize(state)
    lines = [line.replace(state["output_pdf"], os.path.basename(state["output_pdf"]))
                 .replace(state["output_report"], os.path.basename(state["output_report"])) for line in lines]
    with open(state["output_report"], encoding="utf-8") as handle:
        report = handle.read()
    return " ".join(lines), report, state["output_pdf"], state["output_report"]


def build():
    with gr.Blocks(title="Wayread: make a PDF readable with a screen reader", delete_cache=(600, 600)) as page:
        gr.HTML(HERO)
        gr.HTML(STEPS)
        upload = gr.File(label="Choose a PDF", file_types=[".pdf"], type="filepath", elem_classes="pa-drop")
        go = gr.Button("Make it accessible", variant="primary", elem_classes="pa-go")
        status = gr.Textbox(label="Result", lines=3, interactive=False)
        with gr.Row():
            pdf_out = gr.File(label="Repaired PDF (download)", height=130)
            report_out = gr.File(label="Report (download)", height=130)
        with gr.Accordion("Read the report here", open=False):
            report_text = gr.Textbox(show_label=False, lines=14, interactive=False)
        go.click(fix, inputs=upload, outputs=[status, report_text, pdf_out, report_out], api_name="fix")
    page.queue(default_concurrency_limit=2, max_size=8)
    return page


if __name__ == "__main__":
    build().launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", "7860")), theme=THEME, css=CSS, footer_links=["gradio"])
