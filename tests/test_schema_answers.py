"""Step 6a: answers in the schema's shape ({label, value} points) become the right sentences. No Ollama needed."""
import json

import pytest

from fake_ollama import FakeOllama
from pdfaccess.chart_model import SCHEMA, ask_chart_data, to_writer_shape
from pdfaccess.describe import describe


def answer(kind, series, unit="", **extra):
    return dict({"type": kind, "title": "T", "x_label": "Year", "y_label": "Share", "unit": unit,
                 "series": series}, **extra)


def points(*pairs):
    return [{"label": label, "value": value} for label, value in pairs]


def sentence(raw):
    return describe(to_writer_shape(raw))


def test_one_series_bar_reads_exactly_as_before():
    raw = answer("bar", [{"name": "", "points": points(("A", 3), ("B", 4))}])
    old = {"type": "bar", "title": "T", "x_label": "Year", "y_label": "Share", "categories": ["A", "B"], "values": [3, 4]}
    assert sentence(raw) == describe(old)


def test_a_line_chart_with_two_named_lines():
    raw = answer("line", [{"name": "Men", "points": points(("2019", 5), ("2020", 6))},
                          {"name": "Women", "points": points(("2019", 7), ("2020", 4))}])
    text = sentence(raw)
    assert "There are 2 lines and 2 points." in text
    assert "Men starts at 5 in 2019 and ends at 6 in 2020." in text
    assert "Women starts at 7 in 2019 and ends at 4 in 2020." in text


def test_a_single_line_without_a_name_is_called_by_its_axis():
    raw = answer("line", [{"name": "", "points": points(("2019", 5), ("2020", 6))}])
    assert "Share starts at 5 in 2019" in sentence(raw)


def test_a_pie_chart():
    raw = answer("pie", [{"name": "", "points": points(("Good", "75%"), ("Bad", "25%"))}], unit="%")
    text = sentence(raw)
    assert "Good is 75%" in text and "Bad is 25%" in text and "percent" not in text


def test_a_scatter_plot_uses_scatter_points():
    raw = answer("scatter", [], scatter_points=[{"x": 1, "y": "$2"}, {"x": 3, "y": "$4"}])
    assert "The vertical axis is Share, from 2 dollars to 4 dollars." in sentence(raw)


def test_unknown_becomes_other_and_is_refused():
    with pytest.raises(ValueError):
        sentence(answer("unknown", []))


def test_the_unit_from_the_schema_enum_is_spoken():
    raw = answer("bar", [{"name": "", "points": points(("A", 3), ("B", 4))}], unit="%")
    assert "A is 3 percent, B is 4 percent." in sentence(raw)


def test_an_empty_unit_means_no_unit():
    shaped = to_writer_shape(answer("bar", [{"name": "", "points": points(("A", 3))}], unit=""))
    assert "unit" not in shaped


def test_a_unit_that_conflicts_with_the_values_is_refused():
    raw = answer("bar", [{"name": "", "points": points(("A", "$3"), ("B", "$4"))}], unit="%")
    with pytest.raises(ValueError):
        sentence(raw)


def test_mixed_units_are_refused():
    raw = answer("bar", [{"name": "", "points": points(("A", "3%"), ("B", "$4"))}])
    with pytest.raises(ValueError):
        sentence(raw)


def test_one_unreadable_value_means_the_placeholder():
    raw = answer("bar", [{"name": "", "points": points(("A", 3), ("B", "about 4"))}])
    with pytest.raises(ValueError):
        sentence(raw)


# ---- grouped and stacked bars ----

GROUPED = answer("bar", [{"name": "Men", "points": points(("2019", "51%"), ("2020", "49%"))},
                         {"name": "Women", "points": points(("2019", "44%"), ("2020", "46%"))}])


def test_a_grouped_bar_chart_says_every_value_group_by_group():
    assert sentence(GROUPED) == (
        "Bar chart titled T. The horizontal axis is Year. The vertical axis is Share. "
        "There are 2 groups and 2 series: Men and Women. "
        "2019: Men is 51 percent and Women is 44 percent. 2020: Men is 49 percent and Women is 46 percent. "
        "The highest is Men in 2019 at 51 percent. The lowest is Women in 2019 at 44 percent.")


def test_three_series_and_a_tie_are_named():
    raw = answer("bar", [{"name": "A", "points": points(("x", 1), ("y", 9))},
                         {"name": "B", "points": points(("x", 9), ("y", 2))},
                         {"name": "C", "points": points(("x", 3), ("y", 4))}])
    text = sentence(raw)
    assert "There are 2 groups and 3 series: A, B and C." in text
    assert "x: A is 1, B is 9 and C is 3." in text
    assert "The highest is A in y and B in x at 9." in text


def test_missing_series_names_become_series_1_and_2():
    raw = answer("bar", [{"name": "", "points": points(("x", 1), ("y", 2))},
                         {"name": " ", "points": points(("x", 3), ("y", 4))}])
    assert "2 series: Series 1 and Series 2." in sentence(raw)


def test_series_in_another_order_are_lined_up_by_label():
    raw = answer("bar", [{"name": "A", "points": points(("x", 1), ("y", 2))},
                         {"name": "B", "points": points(("Y", 4), ("x", 3))}])
    assert "x: A is 1 and B is 3. y: A is 2 and B is 4." in sentence(raw)


def test_series_with_different_categories_are_refused():
    raw = answer("bar", [{"name": "A", "points": points(("x", 1), ("y", 2))},
                         {"name": "B", "points": points(("x", 3), ("z", 4))}])
    with pytest.raises(ValueError):
        sentence(raw)


def test_a_line_series_with_a_missing_point_is_described_over_its_own_points():
    # changed with "lines with gaps": a line that stops early is described, not refused (bars stay strict)
    raw = answer("line", [{"name": "A", "points": points(("2019", 1), ("2020", 2))},
                          {"name": "B", "points": points(("2019", 3))}])
    assert "B has one point: 3 in 2019." in sentence(raw)


def test_two_series_with_the_same_name_are_refused():
    raw = answer("bar", [{"name": "A", "points": points(("x", 1))}, {"name": "a", "points": points(("x", 2))}])
    with pytest.raises(ValueError):
        sentence(raw)


def test_a_grouped_bar_with_mixed_units_is_refused():
    raw = answer("bar", [{"name": "A", "points": points(("x", "1%"))}, {"name": "B", "points": points(("x", "$2"))}])
    with pytest.raises(ValueError):
        sentence(raw)


def test_one_slice_per_series_is_read_as_one_pie():
    # seen on ChartQA: the model put every slice in its own series
    raw = answer("pie", [{"name": n, "points": points((n, v))} for n, v in (("UK", 26), ("Spain", 11), ("Italy", 63))])
    assert "There are 3 slices: UK is 26%, Spain is 11%, Italy is 63%." in sentence(raw)


def test_one_bar_per_series_is_read_as_one_bar_chart():
    raw = answer("bar", [{"name": n, "points": points((n, v))} for n, v in (("US", 214.9), ("Brazil", 191.7))])
    assert "There are 2 bars: US is 214.9, Brazil is 191.7." in sentence(raw)


def test_two_series_with_one_shared_group_stay_grouped():
    raw = answer("bar", [{"name": "Men", "points": points(("2019", 51))},
                         {"name": "Women", "points": points(("2019", 44))}])
    assert "There is 1 group and 2 series: Men and Women. 2019: Men is 51 and Women is 44." in sentence(raw)


# ---- odd answers never crash ----

@pytest.mark.parametrize("raw", [
    answer("bar", []), answer("bar", [{"name": "A", "points": []}]), answer("bar", [{"name": "A"}]),
    answer("bar", ["junk", 3, None]), answer("bar", [{"name": "A", "points": ["junk", {"label": "x"}]}]),
    answer("pie", [{"name": "1", "points": points(("a", 1))}, {"name": "2", "points": points(("b", 1))}]),
    answer("line", [{"name": "A", "points": points(("x", 1), ("x", 2))}, {"name": "B", "points": points(("x", 1))}]),
    answer("scatter", [], scatter_points=["junk", {"x": 1}]), answer("table", []), {"type": "bar", "series": 5},
    {"type": "bar"}, {"type": None, "series": []},
])
def test_odd_answers_give_the_placeholder_never_a_crash(raw):
    try:
        sentence(raw)
    except ValueError:
        pass                                              # the honest placeholder


def test_an_answer_in_the_older_shape_is_left_alone():
    old = {"type": "line", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["a"],
           "series": [{"name": "L", "values": [1]}]}
    assert to_writer_shape(old) == old


def test_ask_chart_data_returns_the_writer_shape():
    raw = answer("bar", [{"name": "", "points": points(("A", 3), ("B", 4))}])
    with FakeOllama(answer=json.dumps(raw)) as fake:
        data = ask_chart_data(b"png", host=fake.url)
    assert data["categories"] == ["A", "B"] and data["values"] == [3, 4] and "series" not in data


def test_the_schema_leaves_no_room_for_a_count_mismatch():
    point = SCHEMA["properties"]["series"]["items"]["properties"]["points"]["items"]
    assert point["required"] == ["label", "value"]
    assert SCHEMA["properties"]["unit"]["enum"] == ["", "%", "$", "€", "£", "¥"]
