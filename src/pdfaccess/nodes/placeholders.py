"""Node: replace useless picture labels such as "image 1" with an honest placeholder.

The validator accepts "image 1" as alt text, but a screen reader user learns nothing from it.
This version does NOT write real descriptions yet. That is the next stage (a vision model).
"""
import re

import pikepdf

from ..fixers.untagged_pictures import tag_untagged_pictures

GENERIC_ALT = re.compile(r"^\s*(image|figure|picture|graphic)?\s*\d*\s*$", re.IGNORECASE)
SCAN_ALT = "Scanned picture of page {}. Its text was read with OCR and follows in the document."
OUR_PLACEHOLDER = re.compile(r"^Image on page (\d+|unknown)\. No description available yet\.$")


def is_useless_alt(alt):
    """True only for alt text that is OBVIOUSLY junk, so a real description is never replaced:
    empty, an "image 3"-style label, only symbols (no letter or digit at all), or one character repeated
    (for example the bullets "ﾷ ﾷ ﾷ", "..." or "---"). Single letters, "3D", "Q2", "42" or one Chinese
    character count as real. Our own placeholder is handled separately."""
    text = str(alt or "").strip()
    if not text:
        return True
    if GENERIC_ALT.match(text) and not text.isdigit():     # "image 3", "figure"; a bare number like "42" is kept
        return True
    if not any(ch.isalnum() for ch in text):
        return True
    characters = "".join(text.split())                      # ignore spaces and line breaks
    return len(characters) >= 2 and len(set(characters)) == 1


def _n(count, one, many):
    return f"{count} {one if count == 1 else many}"


def _walk(node, visit, seen):
    if isinstance(node, pikepdf.Array):
        for child in node:
            _walk(child, visit, seen)
        return
    if not isinstance(node, pikepdf.Dictionary):
        return
    key = node.objgen
    if key != (0, 0):
        if key in seen:
            return
        seen.add(key)
    if "/S" in node:
        visit(node)
    if "/K" in node:
        _walk(node.K, visit, seen)


def placeholders(state):
    path = state["working_pdf"]
    changed = pending = forms = 0
    ocr_pages = set(state.get("ocr_pages", []))
    added, added_notes = tag_untagged_pictures(path, skip_pages=ocr_pages)   # real pictures with no tag (W488)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        tree = pdf.Root.get("/StructTreeRoot")
        page_of = {page.obj.objgen: n for n, page in enumerate(pdf.pages, start=1)}

        def visit(elem):
            nonlocal changed, pending, forms
            kind = str(elem.S)
            alt = str(elem.get("/Alt", "")).strip()
            if kind == "/Figure":
                pg = elem.get("/Pg")
                number = page_of.get(pg.objgen, "unknown") if pg is not None else "unknown"
                if number in ocr_pages and (is_useless_alt(alt) or OUR_PLACEHOLDER.match(alt)):
                    # the picture of a scanned page: its text was read with OCR, so say that instead of "no description"
                    elem.Alt = pikepdf.String(SCAN_ALT.format(number))
                elif OUR_PLACEHOLDER.match(alt):
                    pending += 1
                elif is_useless_alt(alt):                  # never true for a real description: those are kept
                    elem.Alt = pikepdf.String(f"Image on page {number}. No description available yet.")
                    changed += 1
                    pending += 1
            elif kind == "/Form" and alt.lower() == "annotation":
                forms += 1

        if tree is not None:
            _walk(tree, visit, set())
        pdf.save(path)

    issues = [i for i in state.get("agent_issues", []) if not i["id"].startswith(("agent:chart-", "agent:form-"))]
    if pending:
        issues.append({"id": "agent:chart-descriptions-pending", "source": "agent", "fixable": False, "count": pending,
                       "description": f"{_n(pending, 'image or chart has', 'images or charts have')} a placeholder instead of a real description."})
    if forms:
        issues.append({"id": "agent:form-field-labels", "source": "agent", "fixable": False, "count": forms,
                       "description": f"{_n(forms, 'form field is', 'form fields are')} labelled only 'Annotation', so a screen reader cannot say what to type."})
    notes = [f"{_n(changed, 'missing or unhelpful image description was', 'missing or unhelpful image descriptions were')} "
             "replaced with an honest placeholder."] if changed else []
    notes = added_notes + notes
    return {"placeholders_pending": pending, "agent_issues": issues, "notes": notes}


def placeholder_figures(path):
    """List the Figures that still hold OUR placeholder, in reading order.

    Return a list of {"page": N, "objgen": (number, generation)}, one per Figure.
    The objgen is the Figure's id inside the PDF. We keep that instead of the Figure itself,
    because a pikepdf object stops working once the file is closed. Piece 3 reopens the file
    and finds the Figure again with pdf.get_object(objgen).
    """
    found = []
    with pikepdf.open(path) as pdf:
        tree = pdf.Root.get("/StructTreeRoot")
        page_of = {page.obj.objgen: n for n, page in enumerate(pdf.pages, start=1)}

        def visit(elem):
            if str(elem.S) != "/Figure":
                return
            if not OUR_PLACEHOLDER.match(str(elem.get("/Alt", "")).strip()):
                return
            pg = elem.get("/Pg")
            number = page_of.get(pg.objgen, 0) if pg is not None else 0
            found.append({"page": number, "objgen": elem.objgen})

        if tree is not None:
            _walk(tree, visit, set())
    return found


def all_figures(path):
    """Every Figure in reading order: [{"number" (counted from 1), "page", "objgen", "alt"}]."""
    found = []
    with pikepdf.open(path) as pdf:
        tree = pdf.Root.get("/StructTreeRoot")
        page_of = {page.obj.objgen: n for n, page in enumerate(pdf.pages, start=1)}

        def visit(elem):
            if str(elem.S) == "/Figure":
                pg = elem.get("/Pg")
                found.append({"number": len(found) + 1, "page": page_of.get(pg.objgen, 0) if pg is not None else 0,
                              "objgen": elem.objgen, "alt": str(elem.get("/Alt", "")).strip()})

        if tree is not None:
            _walk(tree, visit, set())
    return found


def set_figure_description(path, objgen, text, ai_written=False):
    """Write a real description into one Figure's /Alt, replacing our placeholder.

    path   = the working PDF (it is changed in place).
    objgen = the Figure's id, as returned by placeholder_figures().
    text   = the description. Spaces around it are trimmed.
    ai_written = True when a model produced it. We then add a private mark /PDFAccessAIWritten to the Figure.
                 The mark is not read aloud, but tools (and our `tree` command) can still see it.

    Raise ValueError (and change nothing) if the text is empty,
    or if the object with that id is not a Figure.
    """

    text = text.strip()
    if not text:
        raise ValueError("A description cannot be empty")

    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        elem = pdf.get_object(objgen)
        if not isinstance(elem, pikepdf.Dictionary) or str(elem.get("/S")) != '/Figure':
            raise ValueError("The object is not a Figure.")
        elem.Alt = pikepdf.String(text)
        if ai_written:
            elem["/PDFAccessAIWritten"] = True
        elif "/PDFAccessAIWritten" in elem:
            del elem["/PDFAccessAIWritten"]             # a person's own words replace the model's
        pdf.save(path)


