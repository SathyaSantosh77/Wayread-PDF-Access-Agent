"""Command line: pdfaccess fix <file.pdf>

Prints short plain sentences so a screen reader can read the result easily.
Exit code 0 means the file passed and nothing is left for a person, 2 means partly fixed, 1 means an error.

Other commands:
  pdfaccess batch <folder>           repair every PDF in a folder and write a results table
  pdfaccess check                    say what is installed and what is missing
  pdfaccess gui                      open the window (needs wxPython)
  pdfaccess tree <file.pdf>          print the structure tree, to check the tagging by hand
  pdfaccess install-right-click      add "Make accessible" to the Windows right-click menu of PDFs
  pdfaccess uninstall-right-click    remove it again
"""
import argparse
import os
import sys
import tempfile
import time

from . import launcher
from .chart_model import DEFAULT_MODEL
from .errors_db import default_path
from .graph import build_graph
from .tracing import tracer


# What to tell the user after each step finishes. Used by the window's progress bar.
STEP_TEXT = {
    "inspect": "Looked through the PDF",
    "coverage": "Measured how well the file was already tagged",
    "ocr": "Read the scanned pages",
    "tag": "Added headings, tables and reading order",
    "carry_over": "Kept the original's image descriptions",
    "solve": "Set the document settings, checked the pictures and checked the file against PDF/UA",
    "apply_fixers": "Repaired problems the check found",
    "describe_charts": "Described the charts",
    "report": "Wrote the report",
}
STEP_COUNT = 6       # a normal run has about this many steps (the scan step and repeats vary)


def run(path, out_dir=None, lang=None, max_attempts=3, describe=True, model=None, ollama_host=None, progress=None):
    """Repair one PDF. `progress(step_number, text)`, if given, is called after each step finishes."""
    path = os.path.abspath(path)
    if not os.path.isfile(path) or not path.lower().endswith(".pdf"):
        raise FileNotFoundError(f"I could not find a PDF file at {path}.")
    with tempfile.TemporaryDirectory(prefix="pdfaccess_") as work:
        start = {"input_path": path, "out_dir": out_dir or os.path.dirname(path), "work_dir": work,
                 "lang": lang, "max_attempts": max_attempts, "describe": describe, "notes": [],
                 "errors_db": default_path()}
        if model:
            start["model"] = model
        if ollama_host:
            start["ollama_host"] = ollama_host
        graph = build_graph()
        trace = tracer()
        if progress is None and trace is None:
            return graph.invoke(start)
        root = trace.start_observation(name="wayread-run") if trace else None
        final, done, last = start, 0, time.monotonic()
        for mode, chunk in graph.stream(start, stream_mode=["updates", "values"]):
            if mode == "updates":
                done += 1
                for name in chunk:
                    if progress:
                        progress(done, STEP_TEXT.get(name, name))
                    if root:
                        span = root.start_observation(name=name)
                        span.update(metadata={"seconds": round(time.monotonic() - last, 1)})
                        span.end()
                last = time.monotonic()
            else:
                final = chunk                       # the full state after that step
        if root:
            root.end()
            trace.flush()
        return final


def _n(count, one, many):
    return f"{count} {one if count == 1 else many}"


def summarize(state):
    """Return (sentences, exit_code) for a finished run."""
    lines = [f"Done. The repaired copy is saved as {state['output_pdf']}.",
             f"A plain-language report is saved as {state['output_report']}."]
    described = state.get("charts_described", 0)
    if described:
        lines.append(f"{_n(described, 'picture description was', 'picture descriptions were')} written by an AI model "
                     "and marked as AI-written inside the file (it is not read aloud). Please check them.")
    pending = state.get("placeholders_pending", 0)
    if pending:
        lines.append(f"{_n(pending, 'image still has', 'images still have')} a placeholder instead of a description.")
    remaining = len(state.get("agent_issues", [])) + len(state.get("validator_issues", []))
    if state.get("validated") and not state.get("agent_issues"):
        lines.append("The file passed the PDF/UA check.")
        return lines, 0
    if remaining == 0:                  # nothing is wrong that we know of, but veraPDF did not check the file
        lines.append("Nothing needs a person that the agent could find, but the file was not checked "
                     "against the PDF/UA standard because veraPDF is not installed.")
        return lines, 0
    lines.append(f"Some parts still need a person. See the report ({remaining} item(s)).")
    return lines, 2


def _build_parser():
    parser = argparse.ArgumentParser(prog="pdfaccess", description="Make a PDF readable for blind and low-vision readers.")
    sub = parser.add_subparsers(dest="command", required=True)
    fix = sub.add_parser("fix", help="repair one PDF")
    fix.add_argument("pdf")
    fix.add_argument("--out-dir", help="where to save the copy (default: next to the original)")
    fix.add_argument("--lang", help="document language, for example en-US or fr (default: detect)")
    fix.add_argument("--max-attempts", type=int, default=3)
    fix.add_argument("--no-describe", action="store_true", help="skip the AI picture descriptions (no Ollama needed)")
    fix.add_argument("--model", help=f"vision model name in Ollama (default: {DEFAULT_MODEL})")
    fix.add_argument("--host", help="where Ollama listens (default: http://localhost:11434)")
    fix.add_argument("--message-box", action="store_true", help="show the result in a message box (used by the right-click item)")
    batch = sub.add_parser("batch", help="repair every PDF in a folder and measure the results")
    batch.add_argument("folder")
    batch.add_argument("--out-dir", help="where to save the copies and the results (default: <folder>/accessible)")
    batch.add_argument("--lang", help="document language for all files (default: detect each)")
    batch.add_argument("--no-describe", action="store_true")
    batch.add_argument("--model")
    batch.add_argument("--host")
    batch.add_argument("--no-subfolders", action="store_true", help="only the PDFs directly in the folder")
    sub.add_parser("check", help="say what is installed and what is missing")
    sub.add_parser("gui", help="open the window (needs: pip install wxPython)")
    tree = sub.add_parser("tree", help="print the structure tree of a PDF (headings, tables, pictures, reading order)")
    tree.add_argument("pdf")
    describe = sub.add_parser("describe", help="write your own description of one picture in a repaired PDF "
                                                "(with no picture number, list the pictures)")
    describe.add_argument("pdf")
    describe.add_argument("--picture", type=int, help="the picture's number, as the list shows it")
    describe.add_argument("text", nargs="?", help="the description, in quotes")
    sub.add_parser("install-right-click", help="add 'Make accessible' to the right-click menu of PDF files (Windows)")
    sub.add_parser("uninstall-right-click", help="remove the right-click item (Windows)")
    return parser


def _fix(args):
    if args.message_box:
        launcher.beep()
    try:
        state = run(args.pdf, args.out_dir, args.lang, args.max_attempts,
                    describe=not args.no_describe, model=args.model, ollama_host=args.host)
    except Exception as error:                      # plain message instead of a stack trace
        text = f"Something went wrong. {error}"
        (launcher.show_message if args.message_box else print)(text)
        return 1
    lines, code = summarize(state)
    text = "\n".join(lines)
    (launcher.show_message if args.message_box else print)(text)
    return code


def _batch(args):
    from . import batch
    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        print(f"Something went wrong. I could not find a folder at {folder}.")
        return 1
    out_dir = args.out_dir or os.path.join(folder, "accessible")
    rows = batch.run_batch(folder, out_dir, run, recursive=not args.no_subfolders,
                           progress=print, lang=args.lang, describe=not args.no_describe,
                           model=args.model, ollama_host=args.host)
    csv_path, table_path = batch.write_results(rows, out_dir)
    print(batch.summary_table(rows))
    print(f"The table is saved as {table_path} and the per-file numbers as {csv_path}.")
    return 0 if rows and all(r["status"] == "done" for r in rows) else 2


def _describe(args):
    """List the pictures of a PDF, or write a person's description into one of them (the file is changed)."""
    from .nodes.placeholders import all_figures, set_figure_description
    try:
        figures = all_figures(args.pdf)
    except Exception as error:
        print(f"Something went wrong. I could not read {args.pdf}. {error}")
        return 1
    if args.picture is None:
        if not figures:
            print("This file has no tagged pictures.")
        for figure in figures:
            print(f"Picture {figure['number']}, page {figure['page']}: {figure['alt'] or 'no description'}")
        return 0
    if not 1 <= args.picture <= len(figures):
        print(f"There is no picture {args.picture}. The file has {len(figures)} tagged picture(s).")
        return 1
    if not (args.text or "").strip():
        print("Give the description in quotes after the picture number.")
        return 1
    figure = figures[args.picture - 1]
    try:
        set_figure_description(args.pdf, figure["objgen"], args.text)
    except Exception as error:                      # for example the file is open in a PDF reader
        print(f"Something went wrong. I could not save {args.pdf}. {error}")
        return 1
    print(f"Saved. Picture {figure['number']} on page {figure['page']} now says: {args.text.strip()}")
    return 0


def main(argv=None):
    args = _build_parser().parse_args(argv)
    if args.command == "describe":
        return _describe(args)
    if args.command == "fix":
        return _fix(args)
    if args.command == "batch":
        return _batch(args)
    if args.command == "tree":
        from . import tree
        try:
            print("\n".join(tree.tree_lines(args.pdf)))
        except Exception as error:
            print(f"Something went wrong. I could not read {args.pdf}. {error}")
            return 1
        return 0
    if args.command == "gui":
        try:
            from . import gui
        except ImportError:
            print("The window needs wxPython. Run: pip install wxPython")
            return 1
        return gui.main()
    if args.command == "check":
        items = launcher.setup_report()
        for ok, sentence in items:
            print(("Ready. " if ok else "Missing. ") + sentence)
        return 0 if all(ok for ok, _ in items[:3]) else 2        # the tagger, Java and the checker are the must-haves
    try:
        if args.command == "install-right-click":
            launcher.install_context_menu()
            print("Done. Right-click a PDF file and choose Make accessible. On Windows 11, choose Show more options first.")
        else:
            launcher.uninstall_context_menu()
            print("Done. The right-click item was removed.")
    except Exception as error:
        print(f"Something went wrong. {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
