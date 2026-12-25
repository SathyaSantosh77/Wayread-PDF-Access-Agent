"""Tables whose rows have different widths (veraPDF rules 7.2-41, 7.2-42 and 7.2-43) or whose cells overlap (7.2-15).

A screen reader reads a table as a grid, so every row must span the same number of columns (counting ColSpan and
RowSpan). Three kinds of short row are repaired; anything else is left as it is.

  A lone cell in the first row   is the table's title: it becomes the table's Caption.
  A lone cell lower down         is a section or note row: it gets a ColSpan across the whole table.
  A row with too few cells       gets empty cells where its columns are missing, found from where each cell's text
                                 sits under the columns of a full row. If that is not clear, the row is left alone.

Overlapping cells: a cell's ColSpan runs into a spot a RowSpan from above already covers. Where the cell is empty or its
text stops before that column, its ColSpan is trimmed; otherwise the RowSpan is. No cell is added or removed for this.

No text is written or moved, so the page looks the same.
"""
import pdfplumber
import pikepdf

CELLS = ("/TD", "/TH")


def _kids(element):
    kids = element.get("/K")
    return list(kids) if isinstance(kids, pikepdf.Array) else [] if kids is None else [kids]


def _span(cell, key):
    attributes = cell.get("/A")
    attributes = list(attributes) if isinstance(attributes, pikepdf.Array) else [attributes]
    return max([int(a.get(key, 1)) for a in attributes if isinstance(a, pikepdf.Dictionary)] + [1])


def _set_span(cell, key, span):
    attributes = cell.get("/A")
    for a in (list(attributes) if isinstance(attributes, pikepdf.Array) else [attributes]):
        if isinstance(a, pikepdf.Dictionary) and a.get("/O") == "/Table":
            a[key] = span
            return
    table = pikepdf.Dictionary({"/O": pikepdf.Name.Table, key: span})
    if attributes is None:
        cell["/A"] = table
    elif isinstance(attributes, pikepdf.Array):
        attributes.append(table)
    else:
        cell["/A"] = pikepdf.Array([attributes, table])


def _mcids(element, page):
    """(page objgen, mcid) of every piece of text inside a structure element."""
    page = element.get("/Pg", page) if isinstance(element, pikepdf.Dictionary) else page
    for kid in _kids(element):
        if isinstance(kid, int) and page is not None:
            yield page.objgen, int(kid)
        elif isinstance(kid, pikepdf.Dictionary) and "/MCID" in kid:
            where = kid.get("/Pg", page)
            if where is not None:
                yield where.objgen, int(kid.MCID)
        elif isinstance(kid, pikepdf.Dictionary) and "/S" in kid:
            yield from _mcids(kid, page)


def _middle(xs):
    """The middle of a cell's text (from the x of each character), or None when it has none."""
    return (min(xs) + max(xs)) / 2 if xs else None


def _context(root, pdf, plumber):
    """(kind, tables, xs): kind(element) is its standard tag after the RoleMap, tables every Table in the tree, and
    xs(cell, page) the x of every character of the cell's text on the page."""
    role_map = root.get("/RoleMap", {})

    def kind(element):
        name = str(element.get("/S")) if isinstance(element, pikepdf.Dictionary) else ""
        return str(role_map.get(name, name)) if name else ""

    pages = {page.objgen: number for number, page in enumerate(pdf.pages)}
    found = {}

    def xs(cell, page):
        out = []
        for page_key, mcid in _mcids(cell, page):
            if page_key not in pages:
                continue
            number = pages[page_key]
            if number not in found:
                found[number] = {}
                for char in plumber.pages[number].chars:
                    if char.get("mcid") is not None:
                        found[number].setdefault(char["mcid"], []).append((char["x0"] + char["x1"]) / 2)
            out += found[number].get(mcid, [])
        return out

    tables, todo, seen = [], [root], set()
    while todo:
        element = todo.pop()
        for kid in _kids(element):
            if isinstance(kid, pikepdf.Dictionary) and "/S" in kid and kid.objgen not in seen:
                seen.add(kid.objgen)
                if kind(kid) == "/Table":
                    tables.append(kid)
                todo.append(kid)
    return kind, tables, xs


def _rows(table, kind):
    rows = []
    for kid in _kids(table):
        if kind(kid) == "/TR":
            rows.append(kid)
        elif kind(kid) in ("/THead", "/TBody", "/TFoot"):
            rows += [row for row in _kids(kid) if kind(row) == "/TR"]
    return rows


def fix_table_rows(path):
    """Make every row of every table span the same number of columns. Returns how many rows were repaired."""
    plumber = pdfplumber.open(path)                             # where the text sits; closed before saving
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None:
            plumber.close()
            return 0
        kind, tables, xs = _context(root, pdf, plumber)
        fixed = 0
        for table in tables:
            rows = _rows(table, kind)
            if len(rows) < 2:
                continue
            widths, carried, below = [], [], []                 # below: (columns, rows still to cover)
            for row in rows:
                cells = [cell for cell in _kids(row) if kind(cell) in CELLS]
                carried.append(sum(columns for columns, _ in below))
                widths.append(carried[-1] + sum(_span(cell, "/ColSpan") for cell in cells))
                below = [(c, left - 1) for c, left in below if left > 1]
                below += [(_span(cell, "/ColSpan"), _span(cell, "/RowSpan") - 1) for cell in cells
                          if _span(cell, "/RowSpan") > 1]
            full = max(widths)
            if len(set(widths)) == 1:
                continue
            # where each column sits: from a full row with no merged cells and nothing carried from above
            columns = None
            for row, width, carry in zip(rows, widths, carried):
                cells = [cell for cell in _kids(row) if kind(cell) in CELLS]
                if width == full and not carry and len(cells) == full:
                    page = row.get("/Pg", table.get("/Pg"))
                    middles = [_middle(xs(cell, page)) for cell in cells]
                    if None not in middles and middles == sorted(middles):
                        columns = middles
                        break
            for index, (row, width, carry) in enumerate(zip(rows, widths, carried)):
                cells = [cell for cell in _kids(row) if kind(cell) in CELLS]
                if width == full or carry or not cells:
                    continue
                if len(cells) == 1 and index == 0 and _span(cells[0], "/ColSpan") == 1:
                    cell, parent = cells[0], row.P                # the title: the cell becomes the table's Caption
                    cell["/S"] = pikepdf.Name.Caption
                    cell["/P"] = table
                    parent["/K"] = pikepdf.Array([k for k in _kids(parent) if not (
                        isinstance(k, pikepdf.Dictionary) and k.objgen == row.objgen)])
                    table["/K"] = pikepdf.Array([cell] + _kids(table))
                elif len(cells) == 1:
                    _set_span(cells[0], "/ColSpan", full)                  # a section or note row across the whole table
                elif columns is not None and all(_span(cell, "/ColSpan") == 1 for cell in cells):
                    page = row.get("/Pg", table.get("/Pg"))
                    middles = [_middle(xs(cell, page)) for cell in cells]
                    if None in middles:
                        continue
                    spots = [min(range(full), key=lambda c, m=m: abs(columns[c] - m)) for m in middles]
                    if spots != sorted(set(spots)):
                        continue                                  # two cells under one column: not clear
                    filled = {spot: cell for spot, cell in zip(spots, cells)}
                    kind_of_cell = cells[0].S
                    new = []
                    for column in range(full):
                        new.append(filled.get(column) or pdf.make_indirect(pikepdf.Dictionary(
                            Type=pikepdf.Name.StructElem, S=kind_of_cell, P=row)))
                    others = [k for k in _kids(row) if not (isinstance(k, pikepdf.Dictionary) and kind(k) in CELLS)]
                    row["/K"] = pikepdf.Array(new + others)
                else:
                    continue
                fixed += 1
        plumber.close()
        if fixed:
            pdf.save(path)
    return fixed



def fix_overlapping_cells(path):
    """Where a cell's ColSpan runs into a cell that a RowSpan from above already covers, trim one of the two spans:
    the ColSpan when the cell is empty or its text stops before the covered column, else the RowSpan. Returns how many
    spans were trimmed."""
    plumber = pdfplumber.open(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None:
            plumber.close()
            return 0
        kind, tables, xs = _context(root, pdf, plumber)
        fixed = 0
        for table in tables:
            for _ in range(10):                                  # one trim at a time, then lay the grid out again
                trim = _first_overlap(table, kind, xs)
                if trim is None:
                    break
                cell, key, span = trim
                _set_span(cell, key, span)
                fixed += 1
        plumber.close()
        if fixed:
            pdf.save(path)
    return fixed


def _first_overlap(table, kind, xs):
    """Lay the table out as a grid. At the first cell whose ColSpan runs into a spot a RowSpan already covers, return
    (cell, "/ColSpan" or "/RowSpan", new span) for the span to trim, or None when nothing overlaps."""
    taken, page = {}, table.get("/Pg")                           # (row, column) -> (cell, its first row)
    for r, row in enumerate(_rows(table, kind)):
        column = 0
        for cell in [c for c in _kids(row) if kind(c) in CELLS]:
            while (r, column) in taken:
                column += 1
            cols, rows = _span(cell, "/ColSpan"), _span(cell, "/RowSpan")
            for c in range(column, column + cols):
                if (r, c) in taken:
                    above, first = taken[(r, c)]
                    here, there = xs(cell, cell.get("/Pg", row.get("/Pg", page))), xs(above, above.get("/Pg", page))
                    if not here or (there and max(here) < min(there)):   # its text (if any) stops before that column
                        return cell, "/ColSpan", c - column
                    return above, "/RowSpan", r - first
            for c in range(column, column + cols):
                for below in range(r, r + rows):
                    taken[(below, c)] = (cell, r)
            column += cols
    return None
