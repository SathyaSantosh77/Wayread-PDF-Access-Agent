"""Node: look at the file, copy it to a working folder, find scanned pages."""
import os
import shutil

from pypdf import PdfReader
from ..pdf_images import colour_only_charts, find_drawn_charts, find_images
from ..contrast import faint_text


def inspect_pdf(state):
    src = state["input_path"]
    reader = PdfReader(src)
    if reader.is_encrypted:
        raise ValueError("This PDF is password protected. Remove the password first, then try again.")
    os.makedirs(state["work_dir"], exist_ok=True)
    working = os.path.join(state["work_dir"], "working.pdf")
    shutil.copyfile(src, working)

    scanned = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        try:
            has_image = len(page.images) > 0
        except Exception:
            has_image = False
        if len(text) < 20 and has_image:      # a picture and almost no real text
            scanned.append(number)

    count = len(reader.pages)
    notes = [f"The file has {count} page{'' if count == 1 else 's'}."]
    if scanned:
        notes.append("These pages look like pictures of text: " + ", ".join(map(str, scanned)) + ".")
    images = [pic for pic in find_images(src) if pic["page"] not in scanned]
    drawn = [page for page in find_drawn_charts(src) if page not in scanned]
    issues = []
    if drawn:
        pages_text = ", ".join(map(str, drawn))
        notes.append(f"These pages may hold a chart that is drawn instead of stored as a picture: {pages_text}.")
        issues.append({"id": "agent:drawn-charts", "source": "agent", "fixable": False, "count": len(drawn),
                       "description": "These pages may hold a drawn chart that the agent cannot describe yet, so a reader "
                                      f"gets no description for it: {pages_text}."})
    faint = faint_text(src, scanned)
    if faint:
        pages_text = "; ".join(f"page {f['page']}, contrast {f['lowest_ratio']}:1, for example \"{f['text']}\""
                               for f in faint)
        notes.append(f"Some text may be too faint to read on {len(faint)} page{'' if len(faint) == 1 else 's'}.")
        issues.append({"id": "agent:low-contrast", "source": "agent", "fixable": False, "count": len(faint),
                       "description": "Some text may be too faint against its background for people with low vision "
                                      f"to read; the agent did not change the colours: {pages_text}."})
    colour_only = colour_only_charts(src, drawn)
    if colour_only:
        pages_text = "; ".join(f"page {c['page']}, {c['series']} series, closest colours {c['lowest_ratio']}:1"
                               for c in colour_only)
        notes.append(f"A drawn chart may tell its series apart only by colour on {len(colour_only)} "
                     f"page{'' if len(colour_only) == 1 else 's'}.")
        issues.append({"id": "agent:colour-only-charts", "source": "agent", "fixable": False, "count": len(colour_only),
                       "description": "These pages may hold a drawn chart whose series can be told apart only by colour, "
                                      "so a colour-blind reader or a greyscale print cannot tell them apart; the agent did "
                                      f"not change the chart: {pages_text}."})
    return {"working_pdf": working, "pages": len(reader.pages), "scanned_pages": scanned, "drawn_chart_pages": drawn,
            "faint_text_pages": [f["page"] for f in faint],
            "colour_only_chart_pages": [c["page"] for c in colour_only], "attempts": 0, "last_repair_ids": [], "fixable_ids": [], "agent_issues": issues,
            "validator_issues": [], "validated": None, "notes": notes, "images": images}
