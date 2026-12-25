"""Fixer for veraPDF rule 7.4.2-1: heading levels must not skip (H1 then H3 with no H2 between).

A screen reader user jumps through a document by heading level. A skipped level looks like a missing section. We
renumber the heading tags in reading order and keep the shape: a heading stays under the heading it was under, and
headings that were at the same level stay at the same level. So H1, H3, H3, H2 becomes H1, H2, H2, H2. Only tag
names change; the page looks the same.
"""
import re

import pikepdf


def _headings(root):
    """Every H1 to H6 tag in reading order, with its level (custom tag names are read through the role map)."""
    roles = root.get("/RoleMap", {})
    found, seen = [], set()

    def walk(element):
        if not isinstance(element, pikepdf.Dictionary) or (element.is_indirect and element.objgen in seen):
            return
        if element.is_indirect:
            seen.add(element.objgen)
        tag = str(element.get("/S", ""))
        standard = str(roles.get(tag, tag))
        if re.fullmatch(r"/H[1-6]", standard):
            found.append((element, int(standard[2])))
        kids = element.get("/K")
        for kid in kids if isinstance(kids, pikepdf.Array) else [kids]:
            walk(kid)

    walk(root)
    return found


def fix_heading_levels(path):
    """Renumber heading tags so no level is skipped. Returns how many tags changed."""
    changed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None:
            return 0
        open_levels = []                                        # (level in the file, new level) of the headings above
        for element, level in _headings(root):
            while open_levels and open_levels[-1][0] >= level:
                open_levels.pop()
            new = open_levels[-1][1] + 1 if open_levels else 1
            open_levels.append((level, new))
            if new != level:
                element.S = pikepdf.Name(f"/H{new}")
                changed += 1
        if changed:
            pdf.save(path)
    return changed
