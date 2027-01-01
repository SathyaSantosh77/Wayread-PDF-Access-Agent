import pytest
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfaccess.contrast import contrast_ratio, enough_contrast, faint_text, is_large, luminance, to_rgb
from pdfaccess.nodes.inspect_pdf import inspect_pdf

BLACK, WHITE = (0, 0, 0), (1, 1, 1)
GREY_767676 = (0x76 / 255,) * 3
GREY_777777 = (0x77 / 255,) * 3


def test_black_on_white_is_21_and_a_colour_on_itself_is_1():
    assert contrast_ratio(BLACK, WHITE) == pytest.approx(21)
    assert contrast_ratio(WHITE, WHITE) == pytest.approx(1)
    assert luminance(BLACK) == 0 and luminance(WHITE) == pytest.approx(1)


def test_grey_767676_on_white_is_about_4_54_and_passes_normal_text():
    assert contrast_ratio(GREY_767676, WHITE) == pytest.approx(4.54, abs=0.01)
    assert enough_contrast(GREY_767676, WHITE)


def test_grey_777777_fails_normal_text_but_passes_large_text():
    assert contrast_ratio(GREY_777777, WHITE) == pytest.approx(4.48, abs=0.01)
    assert not enough_contrast(GREY_777777, WHITE)
    assert enough_contrast(GREY_777777, WHITE, large=True)


def test_the_ratio_is_the_same_whichever_colour_comes_first():
    assert contrast_ratio(WHITE, GREY_767676) == contrast_ratio(GREY_767676, WHITE)


def test_grey_and_cmyk_give_the_same_as_their_rgb_forms():
    assert to_rgb((0.5,)) == (0.5, 0.5, 0.5)
    assert to_rgb((0, 0, 0, 1)) == BLACK
    assert to_rgb((0, 0, 0, 0)) == WHITE
    assert contrast_ratio((0,), (0, 0, 0, 0)) == pytest.approx(21)


def test_a_missing_or_odd_colour_is_unknown():
    assert to_rgb(None) is None and to_rgb(()) is None and to_rgb((0.1, 0.2)) is None
    assert to_rgb([0.2, 0.2, 0.2]) == (0.2, 0.2, 0.2)             # a list becomes a tuple


def test_a_grey_given_as_a_bare_number_or_a_pattern_name_does_not_crash():
    assert to_rgb(0.5) == (0.5, 0.5, 0.5) and to_rgb(0) == BLACK
    assert to_rgb("P1") is None and to_rgb(("P",)) is None


def test_large_text_is_18_pt_or_14_pt_bold():
    assert is_large(18) and is_large(14, bold=True)
    assert not is_large(14) and not is_large(12, bold=True)


# faint_text: whole files, drawn with reportlab into a temporary folder

GREY_999999, GREY_3_5 = "#999999", "#8a8a8a"       # about 2.8:1 and about 3.5:1 on white


def pdf_pages(path, *pages):
    """One page per list of (text, hex colour, size, font)."""
    c = canvas.Canvas(str(path), pagesize=letter)
    for lines in pages:
        for i, (text, colour, size, font) in enumerate(lines):
            c.setFillColor(HexColor(colour))
            c.setFont(font, size)
            c.drawString(72, 700 - i * 40, text)
        c.showPage()
    c.save()
    return str(path)


def test_the_two_test_greys_are_where_they_should_be():
    assert contrast_ratio(HexColor(GREY_999999).rgb(), WHITE) == pytest.approx(2.8, abs=0.05)
    assert contrast_ratio(HexColor(GREY_3_5).rgb(), WHITE) == pytest.approx(3.5, abs=0.05)


def test_light_grey_on_white_is_listed_at_about_2_8(tmp_path):
    path = pdf_pages(tmp_path / "a.pdf", [("Dark enough", "#000000", 12, "Helvetica"),
                                          ("Too faint to read", GREY_999999, 12, "Helvetica")])
    assert faint_text(path) == [{"page": 1, "lowest_ratio": 2.8, "text": "Too faint to read"}]


def test_large_text_at_3_5_passes_but_normal_text_at_3_5_does_not(tmp_path):
    large = pdf_pages(tmp_path / "large.pdf", [("A big heading", GREY_3_5, 20, "Helvetica")])
    bold = pdf_pages(tmp_path / "bold.pdf", [("A bold heading", GREY_3_5, 14, "Helvetica-Bold")])
    normal = pdf_pages(tmp_path / "normal.pdf", [("Body text", GREY_3_5, 12, "Helvetica")])
    assert faint_text(large) == [] and faint_text(bold) == []
    assert faint_text(normal) == [{"page": 1, "lowest_ratio": 3.5, "text": "Body text"}]


def test_one_entry_per_page_with_its_lowest_ratio_and_the_text_cut_to_40(tmp_path):
    long = "A very long line of faint text that goes on well past forty letters"
    path = pdf_pages(tmp_path / "a.pdf", [("Body text", GREY_3_5, 12, "Helvetica"), (long, GREY_999999, 12, "Helvetica")])
    assert faint_text(path) == [{"page": 1, "lowest_ratio": 2.8, "text": long[:40]}]


def test_skipped_pages_are_not_looked_at(tmp_path):
    faint = [("Too faint to read", GREY_999999, 12, "Helvetica")]
    path = pdf_pages(tmp_path / "a.pdf", faint, faint)
    assert [f["page"] for f in faint_text(path, [1])] == [2]
    assert faint_text(path, None) == faint_text(path)


def test_text_whose_background_is_unknown_is_not_judged(tmp_path, monkeypatch):
    import pdfaccess.contrast as contrast
    monkeypatch.setattr(contrast, "text_colours", lambda page: [
        {"text": "over a photo", "colour": (0.6, 0.6, 0.6), "background": None, "size": 12, "bold": False, "top": 1},
        {"text": "in a pattern", "colour": None, "background": WHITE, "size": 12, "bold": False, "top": 2}])
    path = pdf_pages(tmp_path / "a.pdf", [("x", "#000000", 12, "Helvetica")])
    assert faint_text(path) == []


def test_the_inspect_step_reports_faint_text_as_an_issue(tmp_path):
    path = pdf_pages(tmp_path / "a.pdf", [("Fine", "#000000", 12, "Helvetica")],
                     [("Too faint to read", GREY_999999, 12, "Helvetica")])
    result = inspect_pdf({"input_path": path, "work_dir": str(tmp_path / "work")})
    assert result["faint_text_pages"] == [2]
    issue = next(i for i in result["agent_issues"] if i["id"] == "agent:low-contrast")
    assert issue["source"] == "agent" and issue["fixable"] is False and issue["count"] == 1
    assert "page 2" in issue["description"] and "2.8" in issue["description"]
    assert "Too faint to read" in issue["description"] and "did not change the colours" in issue["description"]


def test_a_black_only_file_gets_no_faint_text_issue(tmp_path):
    path = pdf_pages(tmp_path / "a.pdf", [("All black", "#000000", 12, "Helvetica")] * 3)
    result = inspect_pdf({"input_path": path, "work_dir": str(tmp_path / "work")})
    assert result["faint_text_pages"] == [] and result["agent_issues"] == []
