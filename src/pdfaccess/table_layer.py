"""Turn a table that is only a picture into a REAL table for screen readers.

A long image description is read as one paragraph, which a screen reader may break into many lines. A real table
lets the reader say "table, 9 columns" and move cell by cell. We have already read the table (table_grid.py):
the words of every cell and where each cell is. So we:

  1. write each cell's words as INVISIBLE text (text rendering mode 3, the way OCR makes a scan searchable)
     on top of the picture, at the cell's place. Nothing changes in how the page looks;
  2. tag that text as Table > TR > TH / TD in the structure tree, right after the picture's own Figure;
  3. give the picture's Figure a short description that points to the table.

Everything is checked before anything is changed. If any check fails we change nothing and say why, and the caller
keeps the long description instead.
"""
import textwrap

import pikepdf

FONT_NAME = "/PdfAccessF1"
SHORT_FONT_SIZE = 9


def _escape(raw):
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _content_is_clean(page):
    """True when the page's drawing instructions are balanced (q/Q), so wrapping them in q ... Q puts the
    coordinate system back to the page's own before our text is drawn."""
    depth = 0
    for operands, operator in pikepdf.parse_content_stream(page):
        op = str(operator)
        if op == "q":
            depth += 1
        elif op == "Q":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def figure_text(title=None):
    """Kept short on purpose: a long picture description wraps over several lines in a reader, and a listener then
    hears it in pieces. The title is read as the table's caption instead."""
    return "Picture of the table that follows."


def _checked(pdf, figure_objgen, picture):
    """Everything both layers need, checked before anything is changed:
    (page, figure, its parent, the page's parent tree entry, media box), or the reason it cannot be done."""
    page = pdf.pages[picture["page"] - 1]
    figure = pdf.get_object(figure_objgen)
    if not isinstance(figure, pikepdf.Dictionary) or str(figure.get("/S")) != "/Figure":
        return "the picture's Figure was not found"
    if int(page.obj.get("/Rotate", 0)) % 360 != 0:
        return "the page is rotated"
    media = [float(v) for v in page.obj.get("/MediaBox", [])]
    if len(media) != 4:
        return "the page size is not known"
    if "/CropBox" in page.obj and [float(v) for v in page.obj.CropBox] != media:
        return "the page has a crop box"
    if not isinstance(page.obj.get("/Resources"), pikepdf.Dictionary):
        return "the page has no resources of its own"
    if not _content_is_clean(page):
        return "the page's drawing instructions are not balanced"
    root = pdf.Root.get("/StructTreeRoot")
    parent_tree = root.get("/ParentTree") if root is not None else None
    nums = parent_tree.get("/Nums") if parent_tree is not None else None
    key = page.obj.get("/StructParents")
    if nums is None or key is None:
        return "the document structure has no parent tree for this page"
    by_page = None
    for position in range(0, len(nums), 2):
        if int(nums[position]) == int(key):
            by_page = nums[position + 1]
    if not isinstance(by_page, pikepdf.Array):
        return "the parent tree entry of the page was not found"
    parent = figure.get("/P")
    if not isinstance(parent, pikepdf.Dictionary):
        return "the Figure has no parent in the structure tree"
    return page, figure, parent, by_page, media


def _attach(pdf, page, figure, parent, element, stream):
    """Draw our invisible text after the page's own drawing, and put the new element right after the Figure."""
    resources = page.obj.Resources
    fonts = resources.get("/Font")
    if not isinstance(fonts, pikepdf.Dictionary):
        resources.Font = fonts = pikepdf.Dictionary()
    fonts[FONT_NAME] = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding))
    contents = page.obj.get("/Contents")
    existing = list(contents) if isinstance(contents, pikepdf.Array) else [contents]
    page.obj.Contents = pikepdf.Array([pdf.make_stream(b"q\n")] + existing     # the page's own drawing, then
                                      + [pdf.make_stream(b"Q\n" + bytes(stream))])  # our text on the page's coordinates
    siblings = parent.get("/K")
    if isinstance(siblings, pikepdf.Array):
        places = [i for i, item in enumerate(siblings) if isinstance(item, pikepdf.Dictionary) and item.objgen == figure.objgen]
        siblings.insert((places[0] + 1) if places else len(siblings), element)
    else:
        parent.K = pikepdf.Array([siblings, element]) if siblings is not None else pikepdf.Array([element])


def add_description_layer(path, figure_objgen, picture, text, alt):
    """Give the Figure a one-line alt and put the whole description right after it as a paragraph of invisible text.
    A screen reader shows a long alt as a graphic cut into short lines and says "graphic" before each one;
    a paragraph is read as plain sentences. Return (True, None) or (False, reason); the file is only saved
    when everything worked."""
    try:
        text.strip().encode("cp1252")                            # the plain Latin letters of WinAnsi
    except UnicodeEncodeError:
        return False, "the description has characters the invisible text layer cannot hold"
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        found = _checked(pdf, figure_objgen, picture)
        if isinstance(found, str):
            return False, found
        page, figure, parent, by_page, media = found
        per_line = max(30, int((abs(media[2] - media[0]) - 72) / (0.5 * SHORT_FONT_SIZE)))
        lines = textwrap.wrap(text.strip(), per_line)
        leading = SHORT_FONT_SIZE + 2
        top = max(media[1], media[3]) - picture["top"]           # start at the picture's top edge,
        top = max(min(media[1], media[3]) + 36 + leading * len(lines), top)      # but keep every line on the page
        left = min(media[0], media[2]) + max(36.0, picture["x0"])
        mcid = len(by_page)                                      # the array position of a marked-content id is the id
        paragraph = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P,
                                                          P=parent, Pg=page.obj, K=mcid))
        by_page.append(paragraph)
        stream = bytearray((f"q\n/P <</MCID {mcid}>> BDC\nBT\n3 Tr\n{FONT_NAME} {SHORT_FONT_SIZE:.1f} Tf\n"
                            f"{leading} TL\n1 0 0 1 {left:.2f} {top - SHORT_FONT_SIZE:.2f} Tm\n").encode())
        for line in lines:
            stream += b"(" + _escape(line.encode("cp1252")) + b") Tj T*\n"
        stream += b"ET\nEMC\nQ\n"
        _attach(pdf, page, figure, parent, paragraph, stream)
        figure.Alt = pikepdf.String(alt)
        figure["/PDFAccessAIWritten"] = True
        paragraph["/PDFAccessAIWritten"] = True
        pdf.save(path)
    return True, None


def add_table_layer(path, figure_objgen, picture, data, alt=None):
    """Add the invisible text and the Table structure. Return (True, None) or (False, reason).
    The file is only saved when everything worked. alt: the picture's description (default: a pointer to the table)."""
    geometry = data.get("geometry")
    if not geometry:
        return False, "the table's cell positions are not known"
    columns, rows = data["columns"], data["rows"]
    grid = [columns] + rows
    try:
        encoded = [[cell.encode("cp1252") for cell in row] for row in grid]     # the plain Latin letters of WinAnsi
    except UnicodeEncodeError:
        return False, "the table has characters the invisible text layer cannot hold"
    if len(grid) != len(geometry["y_lines"]) - 1 or any(len(r) != len(geometry["x_lines"]) - 1 for r in grid):
        return False, "the cells do not match the grid"

    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        found = _checked(pdf, figure_objgen, picture)
        if isinstance(found, str):
            return False, found
        page, figure, parent, by_page, media = found
        top_edge = max(media[1], media[3])
        left_edge = min(media[0], media[2])

        # --- all checks passed: build everything ---
        picture_width = picture["x1"] - picture["x0"]
        picture_height = picture["bottom"] - picture["top"]
        image_width, image_height = geometry["size"]

        def x_of(px):
            return left_edge + picture["x0"] + px / image_width * picture_width

        def y_of(py):
            return top_edge - (picture["top"] + py / image_height * picture_height)

        table = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Table,
                                                      P=parent, Pg=page.obj))
        table_rows = pikepdf.Array()
        stream = bytearray(b"q\n")
        next_mcid = len(by_page)                       # the array position of a marked-content id is the id itself
        title = (data.get("title") or "").strip()
        if title:                                      # the caption must be the table's first child
            try:
                raw_title = title.encode("cp1252")
            except UnicodeEncodeError:
                return False, "the table has characters the invisible text layer cannot hold"
            caption = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Caption,
                                                            P=table, Pg=page.obj, K=next_mcid,
                                                            PDFAccessText=pikepdf.String(title)))
            by_page.append(caption)
            left, top = x_of(geometry["x_lines"][0]), y_of(geometry["y_lines"][0])
            stream += (f"/P <</MCID {next_mcid}>> BDC\nBT\n3 Tr\n{FONT_NAME} {SHORT_FONT_SIZE:.1f} Tf\n"
                       f"1 0 0 1 {left + 2:.2f} {top + 2:.2f} Tm\n(").encode() + _escape(raw_title) + b") Tj\nET\nEMC\n"
            next_mcid += 1
            table_rows.append(caption)
        for r, row in enumerate(grid):
            tr = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.TR,
                                                       P=table, Pg=page.obj))
            cells = pikepdf.Array()
            c = 0
            while c < len(row):
                text = row[c]
                header = r == 0
                row_header = c == 0 and r > 0
                span = 1
                if r > 0 and c > 0 and not text:
                    # A run of empty cells becomes ONE wide empty cell, so a screen reader says "blank" once
                    # for the run instead of once per cell. The grid stays regular: the spans still add up.
                    while c + span < len(row) and not row[c + span]:
                        span += 1
                cell = pikepdf.Dictionary(Type=pikepdf.Name.StructElem,
                                          S=pikepdf.Name.TH if (header or row_header) else pikepdf.Name.TD,
                                          P=tr, Pg=page.obj)
                if header or row_header:
                    cell.A = pikepdf.Dictionary(O=pikepdf.Name.Table,
                                                Scope=pikepdf.Name.Column if header else pikepdf.Name.Row)
                elif span > 1:
                    cell.A = pikepdf.Dictionary(O=pikepdf.Name.Table, ColSpan=span)
                cell["/PDFAccessText"] = pikepdf.String(text)         # private: lets `tree` show what the cell holds
                cell = pdf.make_indirect(cell)
                if text:
                    cell.K = next_mcid
                    by_page.append(cell)
                    left, right = x_of(geometry["x_lines"][c]), x_of(geometry["x_lines"][c + 1])
                    top, bottom = y_of(geometry["y_lines"][r]), y_of(geometry["y_lines"][r + 1])
                    size = max(4.0, min(float(SHORT_FONT_SIZE), (top - bottom) * 0.6))
                    raw = encoded[r][c]
                    fit = max(20, min(100, int(100 * (right - left - 4) / max(1.0, len(raw) * 0.55 * size))))
                    stream += (f"/P <</MCID {next_mcid}>> BDC\nBT\n3 Tr\n{FONT_NAME} {size:.1f} Tf\n{fit} Tz\n"
                               f"1 0 0 1 {left + 2:.2f} {top - size - 2:.2f} Tm\n(").encode() + _escape(raw) + b") Tj\nET\nEMC\n"
                    next_mcid += 1
                cells.append(cell)
                c += span
            tr.K = cells
            table_rows.append(tr)
        table.K = table_rows
        stream += b"Q\n"

        _attach(pdf, page, figure, parent, table, stream)
        figure.Alt = pikepdf.String(alt or figure_text(data.get("title", "")))
        figure["/PDFAccessAIWritten"] = True
        table["/PDFAccessAIWritten"] = True
        pdf.save(path)
    return True, None
