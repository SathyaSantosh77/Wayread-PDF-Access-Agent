import pytest

from pdfaccess.contrast import contrast_ratio, enough_contrast, is_large, luminance, to_rgb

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


def test_large_text_is_18_pt_or_14_pt_bold():
    assert is_large(18) and is_large(14, bold=True)
    assert not is_large(14) and not is_large(12, bold=True)
