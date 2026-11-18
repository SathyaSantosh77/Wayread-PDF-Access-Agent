"""Print the structure tree of a PDF, to check by hand how the tagging went.

    python -m pdfaccess tree "file (accessible).pdf"

One line per element, indented like the tree: the kind (H1, P, Table, TR, TH, TD, Figure ...), the page,
and for pictures the description a screen reader will say. The order of the lines is the reading order.
"""
import pikepdf


def tree_lines(path):
    lines = []
    with pikepdf.open(path) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None:
            return ["This PDF has no structure tree (no tags). A screen reader has nothing to go on."]
        page_number = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}
        seen = set()

        def walk(node, depth, page):
            if isinstance(node, pikepdf.Array):
                for child in node:
                    walk(child, depth, page)
                return
            if not isinstance(node, pikepdf.Dictionary):
                return
            if node.objgen != (0, 0):
                if node.objgen in seen:
                    return
                seen.add(node.objgen)
            here = page
            if "/Pg" in node:
                here = page_number.get(node.Pg.objgen, page)
            child_depth = depth
            if "/S" in node:
                text = str(node.S).lstrip("/")
                if text == "Document" and depth == 0:          # the root says nothing useful: show its content directly
                    if "/K" in node:
                        walk(node.K, depth, here)
                    return
                if here is not None:
                    text += f"  (page {here})"
                alt = node.get("/Alt")
                held = node.get("/PDFAccessText")
                if held is not None:
                    text += f"  Text: {str(held)}" if str(held).strip() else "  (empty)"
                if alt is not None and str(alt).strip():
                    text += f"  Alt: {str(alt).strip()}"
                    if node.get("/PDFAccessAIWritten") is True:
                        text += "  [AI-written]"
                lines.append("  " * depth + text)
                child_depth = depth + 1
            if "/K" in node:
                walk(node.K, child_depth, here)

        walk(root, 0, None)
    return lines or ["The structure tree is empty."]
