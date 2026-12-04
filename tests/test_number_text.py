import math

import pytest

from pdfaccess.describe import describe, parse_number


@pytest.mark.parametrize("value, number", [
    (12, 12), (12.5, 12.5), ("12", 12), ("17.75%", 17.75), ("22 %", 22), ("1,234", 1234), ("1,234.5", 1234.5),
    ("$1,234", 1234), ("€12", 12), ("£3.5", 3.5), ("-3", -3), ("−3", -3), ("-$5", -5), ("  42  ", 42),
    (" 7.5 ", 7.5), ("12,345,678", 12345678), ("0.5", 0.5), ("140 994", 140994),
    ("140 994", 140994), ("1 234 567.5", 1234567.5),
])
def test_numbers_written_as_text_are_read(value, number):
    assert parse_number(value) == number


@pytest.mark.parametrize("value", [
    True, False, None, "", "   ", "N/A", "n/a", "about 5", "5-10", "12 kg", "1,23", "12.345,6", "1.234.567",
    "1e999", "inf", "nan", "12 34", "1 2345", "1, 234", float("nan"), float("inf"), "%", "$", "12%%", [12], {"v": 12},
])
def test_anything_unclear_is_refused(value):
    assert parse_number(value) is None


def test_parse_number_never_raises_on_odd_input():
    for value in [object(), b"12", 10 ** 400, -0.0, "١٢"]:
        result = parse_number(value)
        assert result is None or (isinstance(result, (int, float)) and math.isfinite(result))


def test_a_bar_chart_with_percent_text_is_described():
    data = {"type": "bar", "title": "T", "x_label": "X", "y_label": "Y",
            "categories": ["a", "b"], "values": ["17.75%", "22%"]}
    text = describe(data)
    assert "a is 17.75" in text and "b is 22" in text


def test_line_pie_and_scatter_with_text_numbers_are_described():
    line = {"type": "line", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["2019", "2020"],
            "series": [{"name": "Rate", "values": ["6.1%", "5.4%"]}]}
    pie = {"type": "pie", "title": "T", "labels": ["Good", "Bad"], "values": ["75%", "25%"]}
    scatter = {"type": "scatter", "title": "T", "x_label": "X", "y_label": "Y", "points": [["1,000", "$2"]]}
    assert "6.1" in describe(line)
    assert "Good is 75%" in describe(pie)
    assert "(1000, 2)" in describe(scatter)


def test_one_unreadable_value_still_means_the_placeholder():
    data = {"type": "bar", "title": "T", "x_label": "X", "y_label": "Y",
            "categories": ["a", "b"], "values": ["17.75%", "about 5"]}
    with pytest.raises(ValueError):                 # describe_charts keeps the honest placeholder on ValueError
        describe(data)


def test_the_models_answer_is_not_changed_in_place():
    data = {"type": "bar", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["a"], "values": ["1,234"]}
    describe(data)
    assert data["values"] == ["1,234"]
