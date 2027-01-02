"""Give back the heading role to a numbered section title that the automatic tagger made into a one-item list.

A title such as "4.1. Are the features measured the same way?" starts like a numbered list item, and the tagger
sometimes tags it as a list of one item: label "4.1." (or "4"), body "Are the features ...". A screen reader then
skips it when moving by headings.

Such a list becomes a heading only on firm evidence from the same file: its text starts with a section number of
two or more parts followed by a capital letter, it is short and all in one font and size, and another heading in the file starts with a
section number of the same depth and is drawn in the same font at the same size ("3.1. Features", tagged H4). The
list then takes that heading's level. Nothing is guessed: without such a heading, the list stays a list.
"""
import re

import pikepdf

from .fixers.headings import fix_heading_levels
from .tag_glyphs import tag_glyphs

SECTION = re.compile(r"^\s*(\d+(?:\.\d+)+)\.?\s*[A-Z]")
HEADING = re.compile(r"^/H([1-6])$")
LONGEST = 150            # letters; a section title is short


def _kids(node):
    kids = node.get("/K")
    return list(kids) if isinstance(kids, pikepdf.Array) else [kids]


def _elements(pdf):
    found, seen, stack = [], set(), [pdf.Root.StructTreeRoot]
    while stack:
        node = stack.pop()
        for kid in _kids(node):
            if isinstance(kid, pikepdf.Dictionary) and "/S" in kid and kid.objgen not in seen:
                seen.add(kid.objgen)
                found.append(kid)
                stack.append(kid)
    return found


def _letters(node, glyphs):
    """The node's letters and its descendants', in drawing order."""
    out = list(glyphs.get(node.objgen, []))
    for kid in _kids(node):
        if isinstance(kid, pikepdf.Dictionary) and "/S" in kid:
            out += _letters(kid, glyphs)
    return [c for c in out if c["text"].strip()]


def _style(chars):
    first = chars[0]
    return first.get("fontname"), round(first["size"], 1)


def _marks(node, page, out):
    """(page, marked-content reference) pairs under node; an int MCID inherits the nearest /Pg."""
    page = node.get("/Pg", page) if isinstance(node, pikepdf.Dictionary) and "/S" in node else page
    for kid in _kids(node):
        if isinstance(kid, int):
            out.append((page, kid))
        elif isinstance(kid, pikepdf.Dictionary) and "/S" in kid:
            _marks(kid, page, out)
        elif isinstance(kid, pikepdf.Dictionary):              # MCR or OBJR: keep as it is
            out.append((kid.get("/Pg", page), kid))
    return out


def _one_item_lists(pdf):
    for node in _elements(pdf):
        if str(node.S) != "/L":
            continue
        items = [k for k in _kids(node) if isinstance(k, pikepdf.Dictionary) and "/S" in k]
        if len(items) == 1 and str(items[0].S) == "/LI" and len(_kids(node)) == 1:
            yield node


def promote_numbered_sections(path):
    """Turn one-item lists that are numbered section titles into headings. Returns the texts promoted."""
    glyphs = tag_glyphs(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        if "/StructTreeRoot" not in pdf.Root:
            return []
        levels = {}                                            # (depth, font, size) -> heading levels seen
        for node in _elements(pdf):
            level = HEADING.match(str(node.S))
            chars = _letters(node, glyphs) if level else []
            number = SECTION.match("".join(c["text"] for c in chars)) if chars else None
            if number:
                key = (number.group(1).count(".") + 1, *_style(chars))
                levels.setdefault(key, set()).add(int(level.group(1)))
        promoted = []
        tree = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)
        owner_of = {}
        for key, owners in tree.items():
            if isinstance(owners, pikepdf.Array):
                for index, owner in enumerate(owners):
                    if isinstance(owner, pikepdf.Dictionary):
                        owner_of.setdefault(owner.objgen, []).append((owners, index))
        for lst in list(_one_item_lists(pdf)):
            chars = _letters(lst, glyphs)
            text = "".join(c["text"] for c in chars)
            number = SECTION.match(text)
            if not number or len({c["page_number"] for c in chars}) != 1:
                continue
            if len(text) > LONGEST or len({_style([c]) for c in chars}) != 1:
                continue                                       # long, or in mixed fonts (a run-in title and its paragraph)
            found = levels.get((number.group(1).count(".") + 1, *_style(chars)), set())
            if len(found) != 1:
                continue
            marks = _marks(lst, lst.get("/Pg"), [])
            pages = {page.objgen for page, _ in marks if isinstance(page, pikepdf.Dictionary)}
            if len(pages) != 1:
                continue
            page = next(p for p, _ in marks if isinstance(p, pikepdf.Dictionary))
            inner = [e for e in _elements_under(lst)]
            lst.S = pikepdf.Name(f"/H{next(iter(found))}")
            lst.Pg = page
            lst.K = pikepdf.Array([ref for _, ref in marks])
            for element in inner:                              # the parent tree now names the heading
                for owners, index in owner_of.get(element.objgen, []):
                    owners[index] = lst
            promoted.append(text)
        if promoted:
            pdf.save(path)
    if promoted:
        fix_heading_levels(path)
    return promoted


def _elements_under(node):
    out = []
    for kid in _kids(node):
        if isinstance(kid, pikepdf.Dictionary) and "/S" in kid:
            out.append(kid)
            out += _elements_under(kid)
    return out
