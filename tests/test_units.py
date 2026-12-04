import pytest

from pdfaccess.describe import describe, parse_number_unit

BAR = {"type": "bar", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["A", "B"]}


@pytest.mark.parametrize("value, result", [
    ("17.75%", (17.75, "%")), ("22 %", (22, "%")), ("$1,234", (1234, "$")), ("€12", (12, "€")), ("£3.5", (3.5, "£")),
    ("¥100", (100, "¥")), ("-$5", (-5, "$")), ("12", (12, None)), (12, (12, None)), ("1,234", (1234, None)),
    ("$5%", (None, None)), ("12 kg", (None, None)), ("", (None, None)), (True, (None, None)),
])
def test_parse_number_unit(value, result):
    assert parse_number_unit(value) == result


def test_a_bar_chart_says_percent():
    text = describe(dict(BAR, values=["17.75%", "20%"]))
    assert "A is 17.75 percent, B is 20 percent" in text
    assert "The highest is B at 20 percent." in text
    assert "percent percent" not in text


def test_a_bar_chart_says_dollars():
    text = describe(dict(BAR, values=["$1,234", "$56"]))
    assert "A is 1234 dollars, B is 56 dollars" in text
    assert "The lowest is B at 56 dollars." in text


def test_a_line_chart_says_the_unit_in_every_sentence():
    line = {"type": "line", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["2019", "2020"],
            "series": [{"name": "Rate", "values": ["6.1%", "5.4%"]}]}
    text = describe(line)
    assert "starts at 6.1 percent in 2019 and ends at 5.4 percent in 2020" in text
    assert "highest point is 6.1 percent" in text and "lowest point is 5.4 percent" in text


def test_a_pie_chart_keeps_its_own_percent_and_never_doubles_it():
    pie = {"type": "pie", "title": "T", "labels": ["Good", "Bad"], "values": ["75%", "25%"], "unit": "%"}
    text = describe(pie)
    assert "Good is 75%" in text and "percent" not in text


def test_a_scatter_plot_says_the_unit_on_the_vertical_axis():
    scatter = {"type": "scatter", "title": "T", "x_label": "Year", "y_label": "Price", "points": [[2019, "$5"], [2020, "$7"]]}
    assert "The vertical axis is Price, from 5 dollars to 7 dollars." in describe(scatter)


def test_the_models_unit_field_is_used_for_plain_numbers():
    assert "A is 3 percent" in describe(dict(BAR, values=[3, 4], unit="%"))


def test_mixed_units_mean_the_placeholder():
    with pytest.raises(ValueError):
        describe(dict(BAR, values=["17%", "$20"]))


def test_a_unit_that_disagrees_with_the_unit_field_means_the_placeholder():
    with pytest.raises(ValueError):
        describe(dict(BAR, values=["$17", "$20"], unit="%"))


def test_a_unit_field_outside_the_list_is_ignored():
    text = describe(dict(BAR, values=[3, 4], unit="kg"))
    assert "A is 3, B is 4" in text and "kg" not in text


def test_no_unit_means_the_sentences_are_as_before():
    assert "A is 3, B is 4." in describe(dict(BAR, values=[3, 4]))
