import pikepdf

from pdfaccess.nodes.placeholders import SCAN_ALT, placeholders
from test_placeholder_figures import make_pdf


def alts(path):
    with pikepdf.open(path) as doc:
        return [str(kid.Alt) for kid in doc.Root.StructTreeRoot.K[0].K]


def test_the_picture_of_an_ocr_page_says_it_was_read_with_ocr_and_is_not_pending(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, "image 1")])
    result = placeholders({"working_pdf": path, "ocr_pages": [1], "agent_issues": []})
    assert alts(path) == [SCAN_ALT.format(1)]
    assert result["placeholders_pending"] == 0


def test_other_pages_still_get_the_honest_placeholder(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, "image 1"), ("Figure", 2, "image 2")])
    result = placeholders({"working_pdf": path, "ocr_pages": [1], "agent_issues": []})
    assert alts(path) == [SCAN_ALT.format(1), "Image on page 2. No description available yet."]
    assert result["placeholders_pending"] == 1


def test_running_twice_changes_nothing_more(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, "image 1")])
    placeholders({"working_pdf": path, "ocr_pages": [1], "agent_issues": []})
    first = alts(path)
    result = placeholders({"working_pdf": path, "ocr_pages": [1], "agent_issues": []})
    assert alts(path) == first and result["placeholders_pending"] == 0


def test_without_ocr_nothing_changes_from_before(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("Figure", 1, "image 1")])
    result = placeholders({"working_pdf": path, "agent_issues": []})
    assert alts(path) == ["Image on page 1. No description available yet."]
    assert result["placeholders_pending"] == 1
