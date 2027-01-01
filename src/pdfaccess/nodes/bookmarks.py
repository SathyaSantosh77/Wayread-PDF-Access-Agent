"""Node step: give a long file bookmarks (the side panel of a PDF viewer) built from its headings.

Each heading becomes one bookmark on its page, nested by level: an H2 sits under the H1 before it. A file that
already has bookmarks keeps the author's own, unchanged.
"""
import pikepdf

from .carry_over import read_headings


def bookmarks(state):
    """Add bookmarks built from the headings, nested by level, unless the file already has some."""
    path = state["working_pdf"]
    headings = read_headings(path)
    if not headings:
        return {}                                   # nothing to build bookmarks from
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        with pdf.open_outline() as outline:
            if outline.root:
                return {}                           # the author's own bookmarks: keep them
            stack = []                              # (level, bookmark) of the headings still open as parents
            for heading in headings:
                item = pikepdf.OutlineItem(heading["text"], heading["page"] - 1)     # pikepdf counts pages from 0
                while stack and stack[-1][0] >= heading["level"]:
                    stack.pop()
                (stack[-1][1].children if stack else outline.root).append(item)
                stack.append((heading["level"], item))
        pdf.save(path)                              # after the outline block, so the bookmarks are written
    return {"notes": [f"Added {len(headings)} bookmarks from the headings, nested by level."]}
