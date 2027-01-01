"""Checks that only report: each reads the finished file and returns plain sentences for the report's
"Please check" part. They never change the file, and they are worded as things for a person to look at, because
each one can be wrong on an unusual file.
"""
import pikepdf


def tags(pdf):
    """Every tag in reading order, as (tag, kind with the role map followed, kinds of the tags above it, page
    number or None). A tag's page comes from its own /Pg, else from the nearest tag above it that has one."""
    page_numbers = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}
    tree = pdf.Root.get("/StructTreeRoot")
    if tree is None:
        return []
    role_map = tree.get("/RoleMap", {})
    found, seen = [], set()

    def resolve(kind):
        for _ in range(10):
            if kind not in role_map:
                break
            kind = str(role_map[kind])
        return kind

    def walk(node, above, page):
        if isinstance(node, pikepdf.Array):
            for child in node:
                walk(child, above, page)
            return
        if not isinstance(node, pikepdf.Dictionary) or "/S" not in node:
            return
        if node.objgen != (0, 0):
            if node.objgen in seen:
                return
            seen.add(node.objgen)
        pg = node.get("/Pg")
        if isinstance(pg, pikepdf.Dictionary) and pg.objgen in page_numbers:
            page = page_numbers[pg.objgen]
        kind = resolve(str(node.S))
        found.append((node, kind, above, page))
        walk(node.get("/K"), above + (kind,), page)

    walk(tree.get("/K"), (), None)
    return found


def pages_text(pages):
    pages = sorted(set(p for p in pages if p))
    return ("page " if len(pages) == 1 else "pages ") + ", ".join(map(str, pages))


def tables_without_headers(path):
    """Tables with no header cell (TH): a screen reader then cannot say which column a number belongs to."""
    with pikepdf.open(path) as pdf:
        found = tags(pdf)
        pages = []
        for index, (node, kind, above, page) in enumerate(found):
            if kind != "/Table":
                continue
            depth = len(above)
            inside = []
            for other in found[index + 1:]:
                if len(other[2]) <= depth:
                    break
                inside.append(other)
            if not any(k == "/TH" for _, k, _, _ in inside):
                pages.append(page or next((p for *_, p in inside if p), None))
    if not pages:
        return []
    return [f"{len(pages)} table(s) have no header cells, so a screen reader cannot say which column a value is in "
            f"({pages_text(pages)}). If a table has a header row, a person should mark it as headers."]


CHECKS = (tables_without_headers,)
