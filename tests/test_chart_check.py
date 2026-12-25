"""Step 6b: the model's chart numbers are checked against numbers printed on the chart (Tesseract)."""
import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from pdfaccess import chart_check
from pdfaccess.chart_check import (agrees, axis_scales, check_chart, match_count, read_printed_numbers,
                                   verify_chart)
from pdfaccess.describe import ESTIMATE_SENTENCE, describe
from pdfaccess.table_grid import find_tesseract

needs_tesseract = pytest.mark.skipif(find_tesseract() is None, reason="needs Tesseract")
BAR = {"type": "bar", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["A", "B", "C"]}


def font():
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, 28)
        except OSError:
            pass
    return ImageFont.load_default(size=28)


def chart(*texts):
    """A white picture with each (text, x, y) printed on it. Returns PNG bytes."""
    image = Image.new("RGB", (700, 420), "white")
    draw = ImageDraw.Draw(image)
    for text, x, y in texts:
        draw.text((x, y), text, fill="black", font=font())
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


LABELLED = chart(("17.75%", 80, 120), ("22%", 300, 60), ("9.5%", 520, 200))


# ---- the rules, no Tesseract needed ----

@pytest.mark.parametrize("value, printed, same", [
    (17.75, 17.75, True), (17.7, 17.75, True), (18, 17.75, True), (17.8, 17.75, True), (16, 17.75, False),
    (0, 0, True), (0, 0.4, False), (1200, 1205, True), (1200, 1250, False), (-20, -20, True), (20, -20, False),
])
def test_agrees(value, printed, same):
    assert agrees(value, printed) is same


def test_one_printed_number_cannot_verify_two_values():
    assert match_count([(50, None), (50, None)], [(50, None), (7, None)]) == 1
    assert match_count([(50, None), (50, None)], [(50, None), (50, None)]) == 2


def test_the_matching_does_not_depend_on_order():
    # greedy would give 18 to the first value (17.75) and leave 18.2 with nothing; the best pairing finds both
    assert match_count([(18, None), (17.75, None)], [(17.75, None), (18.2, None)]) == 2


def test_a_different_unit_does_not_agree():
    assert match_count([(5, "$")], [(5, "%")]) == 0
    assert match_count([(5, "%")], [(5, None)]) == 1


def printed(*items):
    """[(number, unit, box)] as read_printed_numbers returns it."""
    return [(n, None, box) for n, box in items]


def test_an_axis_column_is_found_and_left_out():
    scale = printed((40, (10, 10, 30, 20)), (30, (10, 60, 30, 20)), (20, (10, 110, 30, 20)), (0, (10, 210, 30, 20)))
    labels = printed((31, (200, 50, 30, 20)), (12, (300, 160, 30, 20)))
    assert axis_scales(scale + labels) == {0, 1, 2, 3}           # 10 is missing from the scale: still a scale


def test_numbers_that_are_not_evenly_stepped_are_not_a_scale():
    column = printed((40, (10, 10, 30, 20)), (31, (10, 60, 30, 20)), (12, (10, 110, 30, 20)))
    assert axis_scales(column) == set()


def test_values_that_only_land_on_the_axis_scale_are_not_verified():
    scale = printed((0, (10, 300, 30, 20)), (10, (10, 200, 30, 20)), (20, (10, 100, 30, 20)), (30, (10, 0, 30, 20)))
    verified, detail = check_chart(dict(BAR, values=[10, 20, 30]), scale)
    assert verified is None and "axis" in detail


def test_category_labels_are_not_values():
    years = printed((2019, (100, 400, 60, 20)), (2020, (300, 405, 60, 20)), (2021, (500, 398, 60, 20)))
    data = dict(BAR, categories=["2019", "2020", "2021"], values=[2019, 2020, 2021])
    assert check_chart(data, years)[0] is None


def test_could_not_read_means_none():
    assert check_chart(dict(BAR, values=[1, 2, 3]), None)[0] is None


# ---- the sentences ----

def test_verified_sentences_are_exactly_as_before():
    data = dict(BAR, values=[3, 4, 5])
    assert describe(dict(data, verified=True)) == describe(data)


@pytest.mark.parametrize("flag", [False, None])
def test_the_estimate_sentence_is_added_exactly_once_at_the_end(flag):
    text = describe(dict(BAR, values=[3, 4, 5], verified=flag))
    assert text.count(ESTIMATE_SENTENCE) == 1 and text.endswith(ESTIMATE_SENTENCE)


def test_a_table_never_gets_the_estimate_sentence():
    table = {"type": "table", "title": "T", "columns": ["a", "b"], "rows": [["1", "2"]], "verified": None}
    assert ESTIMATE_SENTENCE not in describe(table)


# ---- with Tesseract ----

@needs_tesseract
def test_printed_numbers_and_their_units_are_read():
    numbers = sorted((n, u) for n, u, _box in read_printed_numbers(LABELLED))
    assert numbers == [(9.5, "%"), (17.75, "%"), (22, "%")]


@needs_tesseract
def test_printed_numbers_verify_a_correct_answer():
    data = verify_chart(LABELLED, dict(BAR, values=["17.75%", "22%", "9.5%"]))
    assert data["verified"] is True
    assert ESTIMATE_SENTENCE not in describe(data)


@needs_tesseract
def test_a_wrong_value_leaves_the_chart_unverified():
    data = verify_chart(LABELLED, dict(BAR, values=[17.75, 22, 40], unit="%"))
    assert data["verified"] is False
    assert describe(data).endswith(ESTIMATE_SENTENCE)


@needs_tesseract
def test_no_printed_numbers_means_none_and_the_estimate_sentence():
    data = verify_chart(chart(("Sales by region", 200, 20)), dict(BAR, values=[3, 4, 5]))
    assert data["verified"] is None
    assert describe(data).endswith(ESTIMATE_SENTENCE)


def test_tesseract_missing_means_none_and_no_crash(monkeypatch):
    monkeypatch.setattr(chart_check, "find_tesseract", lambda: None)
    assert verify_chart(LABELLED, dict(BAR, values=[17.75, 22, 9.5]))["verified"] is None


@pytest.mark.parametrize("picture", [b"", b"not a picture", b"\x89PNG broken"])
def test_a_broken_picture_means_none_and_no_crash(picture):
    assert verify_chart(picture, dict(BAR, values=[1, 2, 3]))["verified"] is None


def test_odd_data_never_raises():
    for data in [{}, {"values": "x"}, {"series": [None, {"values": None}]}, {"points": [None, [1]]}, {"unit": 5}]:
        assert verify_chart(LABELLED, data)["verified"] in (True, False, None)


def test_a_value_a_little_off_a_printed_number_is_near_but_an_exact_one_is_not():
    from pdfaccess.chart_check import near
    assert near(2.7, [2.6, 9.2]) and not near(2.6, [2.6, 9.2]) and not near(4, [2.6, 9.2])


@needs_tesseract
def test_a_value_a_little_off_is_said_with_around_and_needs_no_estimate_sentence():
    data = verify_chart(LABELLED, dict(BAR, values=["17%", "22%", "9.5%"]))       # printed 17.75%: 4% off
    assert data["around"] == [17] and data["all_checked"] is True
    assert "around 17 percent" in describe(data) and ESTIMATE_SENTENCE not in describe(data)
