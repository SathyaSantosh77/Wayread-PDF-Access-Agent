from pdfaccess.nodes.review_checks import review_checks
from pdfaccess.review_checks import tables_without_headers
from tagged import build


def _table(head="TH"):
    return ("Table", [("TR", [(head, "Year"), (head, "Cost")]), ("TR", [("TD", "2020"), ("TD", "5")])])


def test_a_table_with_no_header_cell_is_listed_with_its_page(tmp_path):
    path = build(tmp_path / "a.pdf", [("P", "Intro", 1), ("P", "Later", 2), ("Table", [("TR", [("TD", "2020", 2)], 2)], 2)],
                 pages=2)
    lines = tables_without_headers(path)
    assert len(lines) == 1 and "1 table(s) have no header cells" in lines[0] and "(page 2)" in lines[0]


def test_a_table_with_a_header_row_is_not_listed(tmp_path):
    assert tables_without_headers(build(tmp_path / "a.pdf", [_table("TH")])) == []


def test_the_node_gathers_the_lines_and_survives_a_broken_file(tmp_path):
    path = build(tmp_path / "a.pdf", [_table("TD")])
    assert len(review_checks({"working_pdf": path})["checks"]) == 1
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    assert review_checks({"working_pdf": str(broken)}) == {"checks": []}
