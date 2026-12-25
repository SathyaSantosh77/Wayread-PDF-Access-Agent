"""Tests for the table row fixer. The PDFs are built here, so no sample file is needed."""
import pikepdf

from pdfaccess.fixers.tables import fix_overlapping_cells, fix_table_rows

# column x positions of a 3-column table, and the rows as (y, [(x, text)]): a title, a header, a short row, a note
ROWS = [(700, [(72, "Table 1: Loans")]), (680, [(72, "Loan"), (200, "Rate"), (330, "Limit")]),
        (660, [(72, "Direct"), (330, "$5500")]), (640, [(72, "Rates for 2026")])]


def _pdf(tmp_path, rows=ROWS):
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    table = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Table, Pg=page.obj,
                                                 K=pikepdf.Array()))
    stream, numbers, mcid = b"", pikepdf.Array(), 0
    for y, cells in rows:
        row = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.TR, P=table,
                                                   K=pikepdf.Array()))
        for x, text in cells:
            cell = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.TD, P=row,
                                                        Pg=page.obj, K=mcid))
            stream += b"/P <</MCID %d>> BDC BT /F1 10 Tf %d %d Td (%s) Tj ET EMC\n" % (mcid, x, y, text.encode())
            numbers.append(cell)
            row.K.append(cell)
            mcid += 1
        table.K.append(row)
    page.Contents = pdf.make_stream(stream)
    page.StructParents = 0
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=[table]))
    table.P = document
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document,
                                                ParentTree=pdf.make_indirect(pikepdf.Dictionary(Nums=[0, numbers]))))
    document.P = root
    pdf.Root.StructTreeRoot = root
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def _shape(path):
    """Each kid of the table: "Caption", or a row as its cells (an empty cell is "", a spanning one shows its span)."""
    with pikepdf.open(path) as pdf:
        table = pdf.Root.StructTreeRoot.K.K[0]
        out = []
        for kid in table.K:
            if kid.S == "/Caption":
                out.append("Caption")
            else:
                out.append([("" if "/K" not in c else "x") + (f"c{int(c.A.ColSpan)}" if "/A" in c else "") for c in kid.K])
        return out


def test_title_becomes_caption_note_spans_and_short_row_gets_an_empty_cell_in_its_column(tmp_path):
    path = _pdf(tmp_path)
    assert fix_table_rows(path) == 3
    assert _shape(path) == ["Caption", ["x", "x", "x"], ["x", "", "x"], ["xc3"]]
    assert fix_table_rows(path) == 0                            # every row is as wide as the table now


def test_a_short_row_whose_column_is_not_clear_is_left_alone(tmp_path):
    rows = [(680, [(72, "Loan"), (200, "Rate"), (330, "Limit")]), (660, [(320, "A"), (340, "B")])]
    path = _pdf(tmp_path, rows)                                 # both cells sit under the last column
    assert fix_table_rows(path) == 0
    assert _shape(path) == [["x", "x", "x"], ["x", "x"]]


def _spans(path, spans):
    """Give cells spans: {(row, cell): {"/ColSpan": n} or {"/RowSpan": n}}. Returns the spans after fixing."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        rows = pdf.Root.StructTreeRoot.K.K[0].K
        for (r, c), span in spans.items():
            rows[r].K[c].A = pikepdf.Dictionary({"/O": pikepdf.Name.Table, **span})
        pdf.save(path)
    fixed = fix_overlapping_cells(path)
    with pikepdf.open(path) as pdf:
        rows = pdf.Root.StructTreeRoot.K.K[0].K
        return fixed, {(r, c): dict(rows[r].K[c].A) for r, c in spans}


def test_a_colspan_that_runs_into_a_rowspan_is_trimmed_by_where_the_text_sits(tmp_path):
    # "Rate" spans two rows; below it, "Direct" claims two columns but its text stops before the Rate column
    rows = [(680, [(72, "Loan"), (200, "Rate")]), (660, [(72, "Direct")])]
    fixed, spans = _spans(_pdf(tmp_path, rows), {(0, 1): {"/RowSpan": 2}, (1, 0): {"/ColSpan": 2}})
    assert fixed == 1 and spans[(1, 0)]["/ColSpan"] == 1 and spans[(0, 1)]["/RowSpan"] == 2


def test_when_the_lower_cell_reaches_the_column_the_rowspan_is_trimmed(tmp_path):
    rows = [(680, [(72, "Loan"), (200, "Rate")]), (660, [(72, "A note that runs right across the table")])]
    fixed, spans = _spans(_pdf(tmp_path, rows), {(0, 1): {"/RowSpan": 2}, (1, 0): {"/ColSpan": 2}})
    assert fixed == 1 and spans[(0, 1)]["/RowSpan"] == 1 and spans[(1, 0)]["/ColSpan"] == 2
