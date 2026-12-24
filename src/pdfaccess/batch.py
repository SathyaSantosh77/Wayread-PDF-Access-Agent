"""Run the agent on a whole folder of PDFs and measure how well it did, category by category.

This is where the honest success table comes from. Every number is counted from the files the agent wrote,
not from what the agent says about itself.
"""
import csv
import os
import subprocess
import time

import pikepdf

from . import __version__
from .chart_model import DEFAULT_MODEL
from .nodes.placeholders import _walk

COLUMNS = ["file", "status", "seconds", "pages", "validated", "issues_left", "language_set", "title_set", "headings", "tables",
           "tables_with_headers", "figures", "pictures_found", "described", "placeholders_left", "pages_skipped",
           "drawn_chart_pages", "scanned_pages", "ocr_pages", "commit", "version", "model"]


def structure_stats(path):
    """Count what is really inside the repaired PDF: language, title, headings, tables, figures."""
    stats = {"language_set": False, "title_set": False, "headings": 0, "tables": 0, "tables_with_headers": 0, "figures": 0}
    with pikepdf.open(path) as pdf:
        stats["language_set"] = bool(str(pdf.Root.get("/Lang", "")).strip())
        stats["title_set"] = bool(str(pdf.docinfo.get("/Title", "")).strip())
        tree = pdf.Root.get("/StructTreeRoot")
        if tree is None:
            return stats
        tables = []

        def visit(elem):
            kind = str(elem.S)
            if kind in ("/H", "/H1", "/H2", "/H3", "/H4", "/H5", "/H6"):
                stats["headings"] += 1
            elif kind == "/Figure":
                stats["figures"] += 1
            elif kind == "/Table":
                tables.append(elem)

        _walk(tree, visit, set())
        stats["tables"] = len(tables)
        for table in tables:
            found = []
            _walk(table, lambda e: found.append(str(e.S)) if str(e.S) == "/TH" else None, set())
            if found:
                stats["tables_with_headers"] += 1
    return stats


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=os.path.dirname(__file__),
                              capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""          # no git, for example in the .exe


def _skipped_pages(state):
    for issue in state.get("agent_issues", []):
        if issue.get("id") == "agent:chart-pages-skipped":
            return issue.get("count", 0)
    return 0


def row_for(path, state, seconds):
    row = {"file": os.path.basename(path), "status": "done", "seconds": round(seconds, 1),
           "pages": state.get("pages", 0), "validated": state.get("validated"),
           "pictures_found": len(state.get("images", [])), "described": state.get("charts_described", 0),
           "placeholders_left": state.get("placeholders_pending", 0), "pages_skipped": _skipped_pages(state),
           "drawn_chart_pages": len(state.get("drawn_chart_pages", [])),
           "scanned_pages": len(state.get("scanned_pages", [])), "ocr_pages": len(state.get("ocr_pages", []))}
    ids = [i["id"] for i in state.get("validator_issues", []) + state.get("agent_issues", [])]
    row["issues_left"] = ";".join(ids)
    row.update(structure_stats(state["output_pdf"]))
    return row


def find_pdfs(folder, recursive=True):
    found = []
    for root, _dirs, files in os.walk(folder):
        for name in sorted(files):
            if name.lower().endswith(".pdf") and not name.lower().endswith("(accessible).pdf"):
                found.append(os.path.join(root, name))
        if not recursive:
            break
    return sorted(found)


def run_batch(folder, out_dir, runner, recursive=True, progress=None, **options):
    """Run `runner(path, out_dir=..., **options)` on every PDF. A failing file never stops the others."""
    rows = []
    paths = find_pdfs(folder, recursive)
    for index, path in enumerate(paths, start=1):
        if progress:
            progress(f"{index} of {len(paths)}: {os.path.basename(path)}")
        started = time.time()
        try:
            state = runner(path, out_dir=out_dir, **options)
            rows.append(row_for(path, state, time.time() - started))
        except Exception as error:
            rows.append({"file": os.path.basename(path), "status": f"error: {error}", "seconds": round(time.time() - started, 1)})
    model = "" if options.get("describe") is False else options.get("model") or DEFAULT_MODEL
    stamp = {"commit": _commit(), "version": __version__, "model": model}
    for row in rows:
        row.update(stamp)
    return rows


def _pct(part, whole):
    return "n/a" if not whole else f"{100 * part / whole:.0f}%"


def summary_table(rows):
    """A Markdown table, one line per category, with the real counts."""
    done = [r for r in rows if r["status"] == "done"]
    errors = len(rows) - len(done)

    def total(key):
        return sum(r.get(key, 0) or 0 for r in done)

    checked = [r for r in done if r.get("validated") is not None]
    passed = sum(1 for r in checked if r["validated"])
    with_pictures = [r for r in done if r.get("pictures_found")]
    lines = [
        "| Category | Measured | Result |", "|---|---|---|",
        f"| Files | PDFs processed without an error | {len(done)} of {len(rows)} ({_pct(len(done), len(rows))}); {errors} failed |",
        f"| PDF/UA check | files that passed veraPDF | {passed} of {len(checked)} checked ({_pct(passed, len(checked))}); "
        f"{len(done) - len(checked)} could not be checked |",
        f"| Language | files with a document language | {sum(1 for r in done if r['language_set'])} of {len(done)} "
        f"({_pct(sum(1 for r in done if r['language_set']), len(done))}) |",
        f"| Title | files with a document title | {sum(1 for r in done if r['title_set'])} of {len(done)} "
        f"({_pct(sum(1 for r in done if r['title_set']), len(done))}) |",
        f"| Headings | files with at least one heading | {sum(1 for r in done if r['headings'])} of {len(done)} "
        f"({_pct(sum(1 for r in done if r['headings']), len(done))}) |",
        f"| Tables | tables with header cells | {total('tables_with_headers')} of {total('tables')} "
        f"({_pct(total('tables_with_headers'), total('tables'))}) |",
        f"| Pictures | pictures with an AI-written description | {total('described')} of {total('pictures_found')} found "
        f"({_pct(total('described'), total('pictures_found'))}); {total('placeholders_left')} placeholders left; "
        f"{total('pages_skipped')} page(s) skipped for safety |",
        f"| Files with pictures | files where every picture got a description | "
        f"{sum(1 for r in with_pictures if not r['placeholders_left'])} of {len(with_pictures)} |",
        f"| Drawn charts | pages that may hold a drawn chart (reported, not described) | {total('drawn_chart_pages')} page(s) in "
        f"{sum(1 for r in done if r['drawn_chart_pages'])} file(s) |",
        f"| Scanned pages | scanned pages read with OCR | {total('ocr_pages')} of {total('scanned_pages')} "
        f"({_pct(total('ocr_pages'), total('scanned_pages'))}) |",
        f"| Time | average seconds per file | {_pct(0, 0) if not done else round(total('seconds') / len(done), 1)} |",
    ]
    return "\n".join(lines) + "\n"


def write_results(rows, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "results.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    table_path = os.path.join(out_dir, "summary.md")
    with open(table_path, "w", encoding="utf-8") as handle:
        handle.write("# pdfaccess results\n\n" + summary_table(rows))
    return csv_path, table_path
