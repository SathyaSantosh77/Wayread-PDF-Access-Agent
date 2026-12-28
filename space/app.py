"""The web page for the Wayread demo (Hugging Face Space). Wayread is the public name of the pdfaccess package.

It is a thin wrapper: the upload goes through the same LangGraph agent that the desktop window and the command line
use (pdfaccess.graph.build_graph). No repair logic lives here. This page adds:
  1. limits on file size and page count, because a free shared computer is small;
  2. deleting the files soon after the run;
  3. a live log that shows, step by step, what each node of the agent found in THIS file;
  4. a picture of the agent's graph and what each node does.
Chart descriptions are switched off here: they need a vision model (Ollama), and the free machine has no GPU.
"""
import html
import os
import shutil
import tempfile
import time

import gradio as gr
from pypdf import PdfReader

from pdfaccess import cli
from pdfaccess.graph import build_graph

MAX_MB = 25
MAX_PAGES = 50
KEEP_SECONDS = 600            # uploads and results are deleted this long after the run
RUNS = os.path.join(tempfile.gettempdir(), "pdfaccess_runs")

# ---------------------------------------------------------------- what each node is, in plain words

NODES = {
    "inspect": ("Inspect", "Looks at the file before touching it",
                "Copies the PDF to a work folder (the original is never changed), refuses password-protected files, "
                "and finds the scanned pages, the pictures and the charts that are drawn with lines.",
                "Every later step depends on knowing what is in the file.", "pypdf, pdfplumber"),
    "coverage": ("Check existing tags", "Measures how well the file was already tagged",
                 "Counts the tags the original already has on each page and asks the PDF/UA checker about their "
                 "structure. The verdict is untagged, badly, partly or fully tagged. A fully tagged file keeps its own "
                 "tags and skips Read scans, Tag and Carry over.",
                 "Re-tagging a well-made file would throw away good work, such as the author's image descriptions.",
                 "pikepdf, pdfplumber, veraPDF"),
    "ocr": ("Read scans (OCR)", "Only when some pages are pictures of text",
            "Turns pictures of text into real, selectable text.",
            "A screen reader cannot read a photo of words.", "OCRmyPDF, Tesseract"),
    "tag": ("Tag", "Builds the structure a screen reader navigates by",
            "Adds headings, paragraphs, lists, tables and the reading order, as a new tag tree. Skipped when the "
            "file was already fully tagged.",
            "Screen-reader users jump by heading, list and table; without tags a PDF is one wall of text.",
            "opendataloader-pdf (Java)"),
    "carry_over": ("Carry over", "Keeps the original's good work when tags are rebuilt",
                   "Runs only when the original had tags. Copies the original's real image descriptions onto the "
                   "matching new pictures, keeps its heading levels, and keeps its title and language when they are "
                   "valid.",
                   "A real description written by the author is better than any placeholder.", "pikepdf, pdfplumber"),
    "solve": ("Solve", "Settings, pictures and the standard check, in one step",
              "1. Sets the language, the title and the reading settings.  "
              "2. Gives every picture without a real description an honest placeholder (a real one is never "
              "replaced).  "
              "3. Checks the file against the PDF/UA accessibility standard.",
              "The settings alone fix most failing files; the check is an outside judge, not the agent's own opinion.",
              "veraPDF (PDF/UA-1)"),
    "apply_fixers": ("Repair", "Runs only when the check found something it can fix",
                     "For each failing rule that has a fixer (fonts, character maps, small structure errors), "
                     "repairs a backed-up copy, then goes back to Solve to check again. At most 3 rounds, and it stops "
                     "as soon as nothing improves.",
                     "Some fixes depend on each other; the loop repairs them without ever running forever.",
                     "pikepdf, fontTools"),
    "describe_charts": ("Describe charts", "Desktop app only (needs a local AI model)",
                        "A local vision model reads only the chart type and its numbers; Wayread's own code writes the "
                        "sentence. If anything is unclear, the honest placeholder stays.",
                        "Real chart descriptions, without the AI inventing words.", "Ollama, qwen3-vl (off in this demo)"),
    "report": ("Report", "Saves the copy and says what happened",
               "Saves the repaired copy and a plain-language report: what was fixed, and what still needs a person.",
               "No silent failures.", ""),
}
ORDER = ["inspect", "coverage", "ocr", "tag", "carry_over", "solve", "apply_fixers", "describe_charts", "report"]

# ---------------------------------------------------------------- the agent graph as a picture

_BOX = {"inspect": (60, 20), "coverage": (60, 92), "ocr": (290, 164), "tag": (60, 236), "carry_over": (290, 308),
        "solve": (60, 380), "apply_fixers": (290, 380), "describe_charts": (60, 452), "report": (60, 524)}
_W, _H = 180, 44


def graph_svg(active=None, done=()):
    """The agent graph. `active` is the node running now, `done` the nodes that have finished."""
    def box(name):
        x, y = _BOX[name]
        state = "active" if name == active else ("done" if name in done else "idle")
        label = NODES[name][0]
        return (f'<g class="wr-node wr-{state}"><rect x="{x}" y="{y}" width="{_W}" height="{_H}" rx="10"/>'
                f'<text x="{x + _W / 2}" y="{y + _H / 2 + 5}" text-anchor="middle">{html.escape(label)}</text></g>')

    def arrow(x1, y1, x2, y2):
        return f'<line class="wr-edge" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" marker-end="url(#wr-arrow)"/>'

    def path(d):
        return f'<path class="wr-edge" d="{d}" marker-end="url(#wr-arrow)" fill="none"/>'

    def label(x, y, text):
        return f'<text class="wr-edge-label" x="{x}" y="{y}">{text}</text>'

    parts = [
        arrow(150, 64, 150, 92),                                   # inspect -> coverage
        arrow(150, 136, 150, 236), label(156, 200, "needs tags"),  # coverage -> tag
        path("M 240 114 H 380 V 164"), label(250, 106, "scanned pages"),        # coverage -> ocr
        path("M 330 208 V 222 H 200 V 236"),                       # ocr -> tag
        path("M 60 114 H 30 V 402 H 60"), label(36, 160, "fully tagged: keep"),  # coverage -> solve
        path("M 240 258 H 380 V 308"), label(250, 252, "had tags"),             # tag -> carry over
        arrow(150, 280, 150, 380), label(156, 330, "no tags before"),          # tag -> solve
        path("M 380 352 V 366 H 200 V 380"),                       # carry over -> solve
        arrow(240, 396, 290, 396), label(244, 390, "repair"),      # solve -> repair
        path("M 380 424 V 440 H 200 V 424"), label(250, 470, "check again (up to 3 rounds)"),
        arrow(100, 424, 100, 452), label(106, 446, "done"),        # solve -> describe charts
        arrow(150, 496, 150, 524),                                 # describe charts -> report
    ]
    parts += [box(name) for name in ORDER]
    summary = ("The agent's steps: Inspect, then Check existing tags. A fully tagged file keeps its own tags and goes "
               "straight to Solve. Otherwise Read scans runs when there are scanned pages, then Tag. If the original "
               "had tags, Carry over keeps its image descriptions, heading levels, title and language. Then Solve. "
               "If the check finds something it can fix, Repair runs and Solve checks again, up to three rounds. "
               "Then Describe charts (desktop app only) and Report.")
    return f"""
<figure class="wr-graph">
  <svg viewBox="0 0 500 590" role="img" aria-label="{html.escape(summary)}">
    <defs><marker id="wr-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" class="wr-arrowhead"/></marker></defs>
    {''.join(parts)}
  </svg>
</figure>"""


def node_cards():
    """One card per node: what it does, why, and which tool. <details> works with every screen reader and keyboard."""
    cards = []
    for name in ORDER:
        title, short, does, why, tools = NODES[name]
        tool_line = f"<p><strong>Tools:</strong> {html.escape(tools)}</p>" if tools else ""
        cards.append(f"""
<details class="wr-card"><summary><span class="wr-card-title">{html.escape(title)}</span>
  <span class="wr-card-short">{html.escape(short)}</span></summary>
  <p><strong>What it does:</strong> {html.escape(does)}</p>
  <p><strong>Why:</strong> {html.escape(why)}</p>{tool_line}
</details>""")
    return "".join(cards)


INTRO = f"""
<header class="wr-intro">
  <h1>Wayread</h1>
  <p class="wr-lead">Wayread is an agent for accessible PDFs. It looks at each file, decides what that file needs,
  and does the work on its own: no settings, no manual steps.</p>
  <p class="wr-lead2">It repairs PDFs so screen readers, text-to-speech and other assistive tools can read them.
  The fix is saved in the file, so it works for every reader, on every device.</p>
  <h2 class="wr-sub">What it does, and why it matters</h2>
  <ul class="wr-points">
    <li><strong>Adds structure</strong>: headings, reading order, lists, tables, language and title.
    <span>Assistive tools navigate by this structure. Without it, text can only be read straight through, often in the wrong order.</span></li>
    <li><strong>Keeps good work already in the file.</strong>
    <span>A well-tagged file is not re-tagged, and a real image description is never replaced by a placeholder.</span></li>
    <li><strong>Reads scanned pages.</strong>
    <span>A scan is only a picture. Until its words become real text, nothing can read, search or copy them.</span></li>
    <li><strong>Turns pictures of tables into real tables.</strong>
    <span>A real table can be read cell by cell with its headers; a picture of one cannot.</span></li>
    <li><strong>Describes charts from their numbers</strong> (desktop app).
    <span>A chart's message is its data. Reading out the values gives everyone the same facts, with nothing invented.
    The values are checked against the numbers printed on the chart; when they cannot be confirmed, the description says so.</span></li>
  </ul>
  <p class="wr-limits">Up to {MAX_MB} MB and {MAX_PAGES} pages.</p>
  <p><a class="wr-link" href="how-it-works">How the agent works →</a></p>
</header>
"""

HOW = """
<section class="wr-how" aria-labelledby="wr-how-title">
  <h2 id="wr-how-title">How the agent works</h2>
  <p>Wayread is a <strong>LangGraph</strong> agent: a set of steps (nodes) that share one record of the file and
  decide where to go next. Only the chart step uses AI; every other step is ordinary code you can test.</p>
</section>
"""


FLOW = """
<section class="wr-flow" aria-labelledby="wr-flow-title">
  <h2 id="wr-flow-title">How data flows between the steps</h2>
  <p>All steps share one record of the run (the agent's state). Each step reads what it needs and hands back only
  what it changed; LangGraph merges that into the record and picks the next step.</p>
  <table>
    <thead><tr><th scope="col">Step</th><th scope="col">Reads</th><th scope="col">Writes</th></tr></thead>
    <tbody>
      <tr><td>Inspect</td><td>the uploaded file</td><td>working copy, page count, scanned pages, pictures, drawn charts</td></tr>
      <tr><td>Check existing tags</td><td>the original file</td><td>how well it was already tagged: untagged, badly,
        partly or fully</td></tr>
      <tr><td>Read scans</td><td>scanned pages</td><td>a copy with real text, pages that were read</td></tr>
      <tr><td>Tag</td><td>working copy</td><td>a new copy with the tag tree</td></tr>
      <tr><td>Carry over</td><td>the original file, the new copy</td><td>the original's image descriptions, heading levels,
        title and language, copied onto the new tags</td></tr>
      <tr><td>Solve</td><td>working copy, rules to fix</td><td>language and title notes, placeholders left, PDF/UA result,
        failing rules and which of them can be fixed, attempt count</td></tr>
      <tr><td>Repair</td><td>failing rules that have a fixer</td><td>a repaired copy (backed up first), what was fixed</td></tr>
      <tr><td>Describe charts</td><td>pictures, the AI model setting</td><td>chart descriptions, pictures still with a placeholder</td></tr>
      <tr><td>Report</td><td>the whole record</td><td>the repaired PDF and the report, next to the original</td></tr>
    </tbody>
  </table>
  <p><strong>Decisions:</strong> after Check existing tags, a fully tagged file keeps its own tags and goes straight to
  Solve; otherwise scanned pages go to Read scans first, then Tag. After Tag, a file that had tags before goes to
  Carry over. After Solve, the agent repairs only while something fixable is left, at most 3 rounds, and stops early
  if a round fixes nothing new.</p>
</section>
"""

THEME = gr.themes.Base(primary_hue="indigo", secondary_hue="violet", neutral_hue="slate", radius_size="lg",
                       font=[gr.themes.GoogleFont("Inter"), "system-ui", "sans-serif"])

CSS = """
.gradio-container { max-width: 1240px !important; margin: 0 auto !important; }
.wr-intro { padding: 1.5rem 0 .5rem; }
.wr-intro h1 { margin: 0 0 .5rem; font-size: clamp(2.2rem, 5vw, 3rem); font-weight: 800; letter-spacing: -.03em;
  color: var(--primary-600); }
.dark .wr-intro h1 { color: var(--primary-300); }
.wr-intro p, .wr-how p, .wr-honest li, .wr-card p { line-height: 1.6; color: var(--body-text-color); }
.wr-lead { font-size: 1.1rem; }
.wr-lead2 { font-size: 1rem; }
.wr-limits { margin-top: 1rem !important; font-size: .92rem; color: var(--body-text-color-subdued) !important; }
.wr-how h2, .wr-honest h2, .wr-side h2 { font-size: 1.25rem; margin: 1rem 0 .5rem; color: var(--body-text-color); }
.wr-graph { margin: .5rem 0 1rem; }
.wr-graph svg { width: 100%; max-width: 430px; height: auto; display: block; }
.wr-node rect { fill: var(--background-fill-secondary); stroke: var(--border-color-primary); stroke-width: 1.5; }
.wr-node text { fill: var(--body-text-color); font: 600 14px Inter, system-ui, sans-serif; }
.wr-done rect { fill: color-mix(in srgb, #16a34a 18%, var(--background-fill-secondary)); stroke: #16a34a; }
.wr-active rect { fill: var(--primary-600); stroke: var(--primary-600); }
.wr-active text { fill: #fff; }
.wr-edge { stroke: var(--body-text-color-subdued); stroke-width: 1.5; }
.wr-arrowhead { fill: var(--body-text-color-subdued); }
.wr-edge-label { fill: var(--body-text-color-subdued); font: 12px Inter, system-ui, sans-serif; }
.wr-card { border: 1px solid var(--border-color-primary); border-radius: 12px; padding: .6rem .9rem; margin: .45rem 0;
  background: var(--background-fill-secondary); }
.wr-card summary { cursor: pointer; display: flex; flex-wrap: wrap; gap: .5rem; align-items: baseline; }
.wr-card-title { font-weight: 700; color: var(--body-text-color); }
.wr-card-short { font-size: .9rem; color: var(--body-text-color-subdued); }
.wr-card summary:focus-visible { outline: 3px solid var(--primary-400); outline-offset: 3px; border-radius: 6px; }
.wr-go { min-height: 3.2rem; font-size: 1.1rem !important; font-weight: 700 !important; }
.wr-go:focus-visible, .wr-drop:focus-within { outline: 3px solid var(--primary-400); outline-offset: 3px; }
.wr-log ol { padding-left: 1.2rem; }
.wr-log li { margin: .35rem 0; line-height: 1.5; color: var(--body-text-color); }
.wr-log .wr-step { font-weight: 700; }
.wr-points { margin: .75rem 0 0; padding-left: 1.1rem; }
.wr-points li { margin: .55rem 0; line-height: 1.55; color: var(--body-text-color); }
.wr-points li span { display: block; font-size: .92rem; color: var(--body-text-color-subdued); }
.wr-sub { font-size: 1.05rem; margin: 1.1rem 0 .2rem; color: var(--body-text-color); }
.wr-result { font-size: 1.05rem; font-weight: 600; color: var(--body-text-color); }
.wr-link { font-weight: 600; color: var(--primary-600); text-decoration: underline; }
.dark .wr-link { color: var(--primary-300); }
.wr-flow table { width: 100%; border-collapse: collapse; margin: .5rem 0 1rem; }
.wr-flow th, .wr-flow td { text-align: left; vertical-align: top; padding: .45rem .6rem;
  border-bottom: 1px solid var(--border-color-primary); color: var(--body-text-color); line-height: 1.5; }
.wr-flow p { line-height: 1.6; color: var(--body-text-color); }
"""

# ---------------------------------------------------------------- the run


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


def _findings(name, update):
    """What this node found, from the update it returned. Only real values from the run, nothing invented."""
    found = []
    if name == "inspect":
        found.append(f"{len(update.get('images', []))} picture(s) found")      # pages and scans are in its notes
    elif name == "solve" and "validated" in update:
        verdict = {True: "passes PDF/UA", False: "does not pass PDF/UA yet", None: "the PDF/UA check could not run"}
        found.append(verdict.get(update["validated"], "checked"))
    elif name == "describe_charts" and not update:
        found.append("switched off in this demo (it needs a local AI model; the desktop app has it)")
    elif name == "report":
        found.append("saved the repaired PDF and the report")
    return found


def _log_html(entries):
    if not entries:
        return '<div class="wr-log"><p>Steps will appear here while the agent works.</p></div>'
    items = []
    for name, found, notes in entries:
        text = "; ".join(found + notes)
        items.append(f'<li><span class="wr-step">{html.escape(NODES.get(name, (name,))[0])}</span>'
                     f'{": " + html.escape(text) if text else ""}</li>')
    return f'<div class="wr-log" aria-live="polite"><h2>What the agent did with your file</h2><ol>{"".join(items)}</ol></div>'


def _hidden():
    return gr.update(value=None, visible=False)


def fix(upload):
    """Repair one upload, showing each node as it finishes. Yields (log, result, pdf button, report button)."""
    if not upload:
        yield _log_html([]), "Please choose a PDF first.", _hidden(), _hidden()
        return
    os.makedirs(RUNS, exist_ok=True)
    _clean_old(RUNS)
    problem = check_size(upload)
    if problem:
        yield _log_html([]), problem, _hidden(), _hidden()
        return
    folder = tempfile.mkdtemp(dir=RUNS)
    name = os.path.basename(upload)
    source = os.path.join(folder, name if name.lower().endswith(".pdf") else name + ".pdf")
    shutil.copyfile(upload, source)
    out_dir = os.path.join(folder, "out")
    work = os.path.join(folder, "work")
    os.makedirs(work, exist_ok=True)
    # the same start record that cli.run uses
    start = {"input_path": source, "out_dir": out_dir, "work_dir": work, "lang": None, "max_attempts": 3,
             "describe": False, "notes": []}
    entries, final = [], start
    yield _log_html(entries), "Working…", _hidden(), _hidden()
    try:
        for mode, chunk in build_graph().stream(start, stream_mode=["updates", "values"]):
            if mode == "values":
                final = chunk
                continue
            for node, update in chunk.items():
                update = update or {}
                entries.append((node, _findings(node, update), list(update.get("notes", []))))
                yield _log_html(entries), "Working…", _hidden(), _hidden()
    except Exception as error:                    # never fail silently: say what happened, in plain words
        yield (_log_html(entries),
               f"Something went wrong, and no repaired file was made. {error}", _hidden(), _hidden())
        return
    lines, _ = cli.summarize(final)
    lines = [line.replace(final["output_pdf"], os.path.basename(final["output_pdf"]))
                 .replace(final["output_report"], os.path.basename(final["output_report"])) for line in lines]
    yield (_log_html(entries), " ".join(lines),
           gr.update(value=final["output_pdf"], visible=True), gr.update(value=final["output_report"], visible=True))


def build():
    """Two pages: the tool ("Try it", at /) and "How it works" (at /how-it-works). Gradio adds a nav bar for both."""
    with gr.Blocks(title="Wayread: make PDFs accessible", delete_cache=(600, 600)) as page:
        with gr.Row(equal_height=False):
            with gr.Column(scale=5, min_width=320):
                gr.HTML(INTRO)                      # what Wayread brings
            with gr.Column(scale=6, min_width=320, elem_classes="wr-side"):
                upload = gr.File(label="Choose a PDF", file_types=[".pdf"], type="filepath", elem_classes="wr-drop")
                go = gr.Button("Make it accessible", variant="primary", elem_classes="wr-go")
                result = gr.Markdown(elem_classes="wr-result")
                with gr.Row():
                    pdf_button = gr.DownloadButton("Download the repaired PDF", visible=False)
                    report_button = gr.DownloadButton("Download the report", visible=False, variant="secondary")
                log = gr.HTML(_log_html([]))
        go.click(fix, inputs=upload, outputs=[log, result, pdf_button, report_button], api_name="fix")
    with page.route("How it works", "/how-it-works"):
        gr.HTML(HOW)
        with gr.Row(equal_height=False):
            with gr.Column(scale=5, min_width=320):
                gr.HTML(graph_svg())
            with gr.Column(scale=6, min_width=320):
                gr.HTML('<h2>What each step does</h2>' + node_cards())
        gr.HTML(FLOW)
    page.queue(default_concurrency_limit=2, max_size=8)
    return page


PAGE_JS = """() => {
  document.querySelector('.wr-result')?.setAttribute('role', 'status');
  const name = () => document.querySelector('.wr-drop button[aria-dropeffect]')
      ?.setAttribute('aria-label', 'Drop File Here or Click to Upload a PDF');
  name();
  new MutationObserver(name).observe(document.body, { childList: true, subtree: true });
}"""


if __name__ == "__main__":
    build().launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", "7860")), theme=THEME, css=CSS,
                   footer_links=["gradio"], js=PAGE_JS)
