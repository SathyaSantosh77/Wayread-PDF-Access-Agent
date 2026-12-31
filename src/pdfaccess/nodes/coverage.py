"""Node: measure how well the ORIGINAL PDF (state["input_path"]) is already tagged. It changes nothing.

It returns:
    {"coverage": {
        "tagged": bool,               # M1: /StructTreeRoot exists and /MarkInfo /Marked is true
        "tag_count": int,             # M1/M2: how many tags the tree has
        "pages": int,
        "pages_with_tags": int,       # M2: pages that at least one tag points to (via /Pg)
        "inventory": {...},           # what the author put in: headings, figures, tables, lists, links, language, title
        "failed_rules": [...],        # M4: every veraPDF rule id the original fails, e.g. "7.4.2-1"
        "structure_failures": [...],  # M3/M4: the failed rules that are about the tag structure
        "verdict": str,               # "untagged" / "badly" / "partly" / "fully", read by route_by_coverage
    }}

Wire later (not in this file):
    state.py:  add `coverage: dict` to AgentState
    graph.py:  inspect -> coverage -> existing route_after_inspect (ocr or tag)
    route_by_coverage stays switched off until the verdicts are checked on the samples.
"""
import re
import subprocess

import pikepdf

from .placeholders import OUR_PLACEHOLDER, _walk, is_useless_alt
from .validate import _command, parse_result

MIN_TAGS_PER_PAGE = 2          
MIN_PAGES_COVERED_RATIO = 0.9 


# Not here, because the keep path fills them without re-tagging: 7.3 (a figure with no alt text) and 7.1-3 (content
# left unmarked, such as background boxes; see fixers/untagged_artifacts.py)
STRUCTURE_PREFIXES = ("7.4", "7.5")
HEADING = re.compile(r"^/H([1-6]?)$")

def is_tagged(pdf):
    """Return (has_tree, marked, tag_count) for an open pikepdf.Pdf."""
    tree = pdf.Root.get("/StructTreeRoot")
    has_tree = tree is not None
    mark_info = pdf.Root.get("/MarkInfo")
    marked = bool(mark_info.get("/Marked", False)) if isinstance(mark_info, pikepdf.Dictionary) else False
    count = [0]

    def visit(_elem):
        count[0] += 1

    if has_tree:
        _walk(tree, visit, set())
    return has_tree, marked, count[0]


def _alt_kind(alt):
    """"missing", "junk" or "real" for a figure's /Alt text."""
    text = str(alt).strip() if alt is not None else ""
    if not text:
        return "missing"
    if OUR_PLACEHOLDER.match(text) or is_useless_alt(text):     # the same rule placeholders.py uses
        return "junk"                           # e.g. "image 3", our placeholder, or stray symbols like "ﾷ ﾷ ﾷ"
    return "real"


def tree_stats(pdf):
    """Walk the tag tree once: tags per page, tag type counts and the author's inventory."""
    page_numbers = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}
    tags_per_page = {}
    type_counts = {}
    inventory = {"headings": [], "figures": [], "tables": 0, "lists": 0, "links": 0,
                 "language": str(pdf.Root.get("/Lang", "")).strip() or None,
                 "title": str(pdf.docinfo.get("/Title", "")).strip() or None}

    def visit(elem):
        kind = str(elem.S)
        type_counts[kind] = type_counts.get(kind, 0) + 1
        pg = elem.get("/Pg")
        page = page_numbers.get(pg.objgen) if isinstance(pg, pikepdf.Dictionary) else None
        if page is not None:
            tags_per_page[page] = tags_per_page.get(page, 0) + 1
        heading = HEADING.match(kind)
        if heading:
            text = str(elem.get("/T") or elem.get("/ActualText") or "").strip()
            inventory["headings"].append({"text": text, "level": int(heading.group(1) or 0), "page": page})
        elif kind == "/Figure":
            inventory["figures"].append({"page": page, "alt": _alt_kind(elem.get("/Alt"))})
        elif kind == "/Table":
            inventory["tables"] += 1
        elif kind == "/L":
            inventory["lists"] += 1
        elif kind == "/Link":
            inventory["links"] += 1

    tree = pdf.Root.get("/StructTreeRoot")
    if tree is not None:
        _walk(tree, visit, set())
    return {"pages": len(pdf.pages), "pages_with_tags": len(tags_per_page), "tags_per_page": tags_per_page,
            "type_counts": type_counts, "inventory": inventory}



def structure_failures(path):
    """Run veraPDF on the ORIGINAL file; return the failed rule ids, or None when it could not be checked."""
    cmd = _command()
    if cmd is None:
        return None                            
    try:
        run = subprocess.run(cmd + ["--flavour", "ua1", "--format", "json", "--maxfailuresdisplayed", "1", path],
                             capture_output=True, text=True, timeout=120)
        _passes, issues = parse_result(run.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, IndexError):
        return None
    return [issue["id"].split(":", 1)[1] for issue in issues]




def decide_verdict(stats, failures):
    """Pure function: return "untagged", "badly", "partly" or "fully", checked in that order."""
    if not stats.get("tagged") or stats.get("tag_count", 0) == 0:
        return "untagged"
    pages = max(stats.get("pages", 0), 1)
    if stats["tag_count"] / pages < MIN_TAGS_PER_PAGE or stats.get("pages_with_tags", 0) / pages < MIN_PAGES_COVERED_RATIO:
        return "badly"
    if failures is None:                        
        return "partly"
    if any(rule.startswith(STRUCTURE_PREFIXES) for rule in failures):
        return "partly"
    return "fully"




def coverage(state):
    """The node: glue parts 1-4 on state["input_path"]; return {"coverage": {...}}. It must NEVER raise."""
    path = state["input_path"]
    try:
        with pikepdf.open(path) as pdf:
            has_tree, marked, tag_count = is_tagged(pdf)
            stats = tree_stats(pdf)
        tagged = has_tree and marked and tag_count > 0
        failed = structure_failures(path) if tagged else []      
        structural = [rule for rule in failed or [] if rule.startswith(STRUCTURE_PREFIXES)]
        result = {"tagged": tagged, "tag_count": tag_count, "pages": stats["pages"],
                  "pages_with_tags": stats["pages_with_tags"], "inventory": stats["inventory"],
                  "failed_rules": failed, "structure_failures": structural}
        result["verdict"] = decide_verdict(result, None if failed is None else structural)
    except Exception as error:                  
        result = {"verdict": "untagged", "error": str(error)}
    return {"coverage": result, "notes": [f"Before any change, the original file was {VERDICT_WORDS[result['verdict']]}."]}


# How each verdict is said in the report, in plain words.
VERDICT_WORDS = {
    "untagged": "not tagged",
    "badly": "badly tagged (its tag tree is empty or very sparse)",
    "partly": "partly tagged (its structure has some problems)",
    "fully": "fully tagged, so its own tags were kept and only the problems the check found were repaired",
}
