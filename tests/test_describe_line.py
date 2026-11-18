import pytest

from pdfaccess.describe import describe_line

TWO_LINES = {
    "type": "line", "title": "Monthly visitors", "x_label": "Month", "y_label": "Visitors (thousands)",
    "categories": ["Jan", "Feb", "Mar", "Apr"],
    "series": [
        {"name": "Website", "values": [10, 14, 9, 20]},
        {"name": "App", "values": [5, 6, 8, 7]},
    ],
}
ONE_LINE = dict(TWO_LINES, series=[{"name": "Website", "values": [10, 14, 9, 20]}])


def test_says_kind_title_and_axes():
    text = describe_line(TWO_LINES)
    assert "line chart" in text.lower()
    assert "Monthly visitors" in text
    assert "Month" in text and "Visitors (thousands)" in text


def test_says_how_many_lines_and_points():
    text = describe_line(TWO_LINES)
    assert "2 lines" in text
    assert "4 points" in text


def test_one_line_is_singular():
    text = describe_line(ONE_LINE)
    assert "1 line" in text and "1 lines" not in text


def test_every_series_is_named_with_first_and_last_value():
    text = describe_line(TWO_LINES)
    assert "Website" in text and "App" in text
    for needle in ("Jan", "Apr", "10", "20", "5", "7"):
        assert needle in text


def test_reports_highest_and_lowest_point_of_each_series():
    text = describe_line(ONE_LINE)
    assert "highest" in text.lower() and "Apr" in text and "20" in text
    assert "lowest" in text.lower() and "Mar" in text and "9" in text


def test_never_uses_trend_words():
    text = describe_line(TWO_LINES).lower()
    for word in ("trend", "increase", "decrease", "grow", "decline", "rising", "falling"):
        assert word not in text


def test_whole_numbers_have_no_decimal_point():
    assert ".0" not in describe_line(TWO_LINES)


@pytest.mark.parametrize("change", [
    {"series": []},
    {"categories": []},
    {"series": [{"name": "A", "values": [1, 2]}]},          # wrong length for 4 categories
    {"series": [{"name": "A", "values": [1, 2, "x", 4]}]},  # not a number
])
def test_unusable_data_raises_value_error(change):
    with pytest.raises(ValueError):
        describe_line(dict(TWO_LINES, **change))
