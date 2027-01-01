import pdfplumber
import pytest

from pdfaccess.contrast import is_large, text_colours

WCAG_GUIDE = r"D:\Agentic AI\Agent\_outside-tests\wcag-guide\wcag-guide.pdf"


class Page:
    def __init__(self, chars, rects=(), images=()):
        self.chars, self.rects, self.images = list(chars), list(rects), list(images)


def chars(text, x=50, top=100, colour=(0,), size=12, font="Arial"):
    return [{"text": ch, "x0": x + 6 * i, "x1": x + 6 * (i + 1), "top": top, "bottom": top + size,
             "non_stroking_color": colour, "size": size, "fontname": font} for i, ch in enumerate(text)]


def box(x0, top, x1, bottom, colour):
    return {"x0": x0, "top": top, "x1": x1, "bottom": bottom, "non_stroking_color": colour, "fill": True}


def test_black_text_on_the_plain_page_is_black_on_white():
    [run] = text_colours(Page(chars("Hello")))
    assert (run["text"], run["colour"], run["background"]) == ("Hello", (0, 0, 0), (1, 1, 1))


def test_text_inside_a_shaded_box_has_the_box_as_background_and_the_last_drawn_box_wins():
    page = Page(chars("Note", colour=(0.4, 0.4, 0.4)),
                rects=[box(0, 0, 600, 800, (0.5,)), box(40, 90, 200, 130, (0.9, 0.9, 0.9))])
    [run] = text_colours(page)
    assert run["colour"] == (0.4, 0.4, 0.4) and run["background"] == (0.9, 0.9, 0.9)


def test_a_box_that_only_partly_covers_the_text_is_not_its_background():
    # a thin rule or a box edge that runs through the letters is not behind them
    [run] = text_colours(Page(chars("Longer line"), rects=[box(40, 90, 200, 105, (0,))]))
    assert run["background"] == (1, 1, 1)


def test_two_badges_side_by_side_stay_two_runs_each_on_its_own_box():
    # found on the WCAG guide: white "Level A" and "NEW" badges next to each other read as white on white
    page = Page(chars("Level A", x=100, colour=(1, 1, 1)) + chars("NEW", x=150, colour=(1, 1, 1)),
                rects=[box(98, 95, 144, 115, (0.04, 0.24, 0.43)), box(148, 95, 170, 115, (0.6, 0.1, 0.1))])
    runs = text_colours(page)
    assert [(run["text"], run["background"]) for run in runs] == [("Level A", (0.04, 0.24, 0.43)),
                                                                   ("NEW", (0.6, 0.1, 0.1))]


def test_text_over_a_picture_has_an_unknown_background():
    [run] = text_colours(Page(chars("Caption"), images=[{"x0": 0, "top": 50, "x1": 300, "bottom": 300}]))
    assert run["background"] is None


def test_runs_split_by_line_and_colour_and_spaces_are_skipped():
    page = Page(chars("Red", colour=(1, 0, 0)) + chars("Blue", x=80, colour=(0, 0, 1))
                + chars("   ", top=130) + chars("Next line", top=150))
    assert [run["text"] for run in text_colours(page)] == ["Red", "Blue", "Next line"]


def test_text_in_a_pattern_has_an_unknown_colour():
    [run] = text_colours(Page(chars("Odd", colour=None)))
    assert run["colour"] is None


def test_bold_comes_from_the_font_name():
    [run] = text_colours(Page(chars("Title", size=24, font="AAAAAA+Arial-BoldMT")))
    assert run["bold"] and is_large(run["size"], run["bold"])


def test_the_wcag_guide_title_is_blue_on_white_bold_and_large():
    pytest.importorskip("pdfplumber")
    import os
    if not os.path.exists(WCAG_GUIDE):
        pytest.skip("the WCAG guide copy is kept outside the repo")
    with pdfplumber.open(WCAG_GUIDE) as pdf:
        title = text_colours(pdf.pages[0])[0]
    assert title["colour"] == (0.0431, 0.2392, 0.4314) and title["background"] == (1, 1, 1)
    assert title["bold"] and is_large(title["size"], title["bold"])
