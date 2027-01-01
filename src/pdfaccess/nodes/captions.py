"""Node: a picture that still has no description but sits right next to a caption that says what it shows gets an
alt text that points to the caption ("Described in the caption below."), so a screen reader user knows where to
listen instead of hearing "No description available yet."

A caption counts only when it starts like one (Figure 3, Fig. 2, Chart 1, Map 4 ...) and has at least
MIN_WORDS words after that label: a bare "Figure 3. Costs" says too little. A person is asked to check each one,
because a long caption can still leave out what the picture shows.
"""
import re

import pdfplumber
import pikepdf

from .placeholders import OUR_PLACEHOLDER, _n

LABEL = re.compile(r"^\s*(figure|fig\.?|chart|graph|map|diagram|image|photo|exhibit|illustration)\s*[\dIVXivx]+[\s.:\u2014-]*",
                   re.IGNORECASE)
MIN_WORDS = 8


def _mcids(node, page, out):
    if isinstance(node, int):
        out.append((page, int(node)))
    elif isinstance(node, pikepdf.Array):
        for child in node:
            _mcids(child, page, out)
    elif isinstance(node, pikepdf.Dictionary):
        if "/MCID" in node:
            out.append((node.get("/Pg", page), int(node.MCID)))
        elif "/S" in node:
            _mcids(node.get("/K"), node.get("/Pg", page), out)


def _text(node, page_of, chars):
    marks = []
    _mcids(node.get("/K"), node.get("/Pg"), marks)
    keys = {(page_of.get(pg.objgen) if isinstance(pg, pikepdf.Dictionary) else None, mcid) for pg, mcid in marks}
    return " ".join("".join(chars.get(key, [])) for key in sorted(keys, key=lambda k: (k[0] or 0, k[1]))).strip()


def _describes(text):
    label = LABEL.match(text)
    return bool(label) and len(text[label.end():].split()) >= MIN_WORDS


def caption_alts(state):
    path = state["working_pdf"]
    chars = {}
    with pdfplumber.open(path) as plumber:
        for number, page in enumerate(plumber.pages, start=1):
            for char in page.chars:
                if char.get("mcid") is not None:
                    chars.setdefault((number, char["mcid"]), []).append(char["text"])
    pointed = []
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        tree = pdf.Root.get("/StructTreeRoot")
        page_of = {page.obj.objgen: n for n, page in enumerate(pdf.pages, start=1)}
        seen = set()

        def walk(parent):
            kids = parent.get("/K")
            kids = list(kids) if isinstance(kids, pikepdf.Array) else [kids]
            for index, kid in enumerate(kids):
                if not isinstance(kid, pikepdf.Dictionary) or "/S" not in kid or kid.objgen in seen:
                    continue
                seen.add(kid.objgen)
                if str(kid.S) == "/Figure" and OUR_PLACEHOLDER.match(str(kid.get("/Alt", "")).strip()):
                    inside = kid.get("/K")
                    inside = list(inside) if isinstance(inside, pikepdf.Array) else [inside]
                    near = [(c, "below") for c in inside if isinstance(c, pikepdf.Dictionary) and c.get("/S") == "/Caption"]
                    near += [(kids[i], where) for i, where in ((index + 1, "below"), (index - 1, "above"))
                             if 0 <= i < len(kids) and isinstance(kids[i], pikepdf.Dictionary)
                             and str(kids[i].get("/S")) in ("/Caption", "/P")]
                    for caption, where in near:
                        if _describes(_text(caption, page_of, chars)):
                            page = OUR_PLACEHOLDER.match(str(kid.Alt).strip()).group(1)
                            kid.Alt = pikepdf.String(f"Image on page {page}. Described in the caption {where}.")
                            pointed.append(page)
                            break
                walk(kid)

        if tree is not None:
            walk(tree)
        if pointed:
            pdf.save(path)
    if not pointed:
        return {}
    pending = max(0, state.get("placeholders_pending", 0) - len(pointed))
    issues = [i for i in state.get("agent_issues", []) if i["id"] != "agent:chart-descriptions-pending"]
    if pending:
        issues.append({"id": "agent:chart-descriptions-pending", "source": "agent", "fixable": False, "count": pending,
                       "description": f"{_n(pending, 'image or chart has', 'images or charts have')} a placeholder "
                                      "instead of a real description."})
    pages = ", ".join(sorted(set(pointed), key=lambda p: int(p) if p.isdigit() else 0))
    return {"placeholders_pending": pending, "agent_issues": issues,
            "notes": [f"{_n(len(pointed), 'picture with no description now points', 'pictures with no description now point')} "
                      "to the caption beside it."],
            "checks": state.get("checks", []) + [
                f"{_n(len(pointed), 'picture says', 'pictures say')} it is described in its caption (pages {pages}). "
                "A person should check that each caption really says what the picture shows."]}
