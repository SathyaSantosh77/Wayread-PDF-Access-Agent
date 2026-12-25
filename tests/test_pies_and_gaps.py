"""Fix 0: pie slice names from series names. Fix 1: line charts whose lines have gaps (ChartQA #121, #69, #39)."""
import pytest

from pdfaccess.chart_model import to_writer_shape
from pdfaccess.describe import ESTIMATE_SENTENCE, describe


def answer(kind, series, **extra):
    return dict({"type": kind, "title": "T", "x_label": "Year", "y_label": "Share", "unit": "", "series": series},
                **extra)


def one_each(pairs):
    """One series per slice: [(series name, point label, value)]."""
    return [{"name": name, "points": [{"label": label, "value": value}]} for name, label, value in pairs]


def sentence(raw):
    return describe(to_writer_shape(raw))


# ---- fix 0: pie slice names ----

def test_121_slice_names_come_from_the_series_names():
    raw = answer("pie", one_each([("Good", "75%", 75), ("Bad", "22%", 22), ("Don't know/Refused (VOL)", "4%", 4)]))
    assert sentence(raw) == ("Pie chart titled T. There are 3 slices: Good is 75%, Bad is 22%, "
                             "Don't know/Refused (VOL) is 4%. The largest slice is Good at 75%. "
                             "The smallest slice is Don't know/Refused (VOL) at 4%.")


def test_69_slice_names_come_from_the_series_names():
    raw = answer("pie", one_each([("Approve", "58%", 58), ("Disapprove", "39%", 39), ("DK", "3%", 3)]), unit="%")
    assert "There are 3 slices: Approve is 58%, Disapprove is 39%, DK is 3%." in sentence(raw)


def test_word_labels_are_kept_as_before():
    raw = answer("pie", one_each([("", "UK", 26), ("", "Spain", 11), ("", "Italy", 63)]))
    assert "UK is 26%, Spain is 11%, Italy is 63%." in sentence(raw)


def test_without_series_names_the_slices_are_said_by_value():
    raw = answer("pie", one_each([("", "75%", 75), ("", "22%", 22), ("", "4%", 4)]))
    assert sentence(raw) == "Pie chart titled T. There are 3 slices: 75%, 22%, 4%."


def test_names_that_are_numbers_too_are_not_used_as_names():
    raw = answer("pie", one_each([("1", "75%", 75), ("2", "25%", 25)]))
    assert "There are 2 slices: 75%, 25%." in sentence(raw)


# ---- fix 1: lines with gaps ----

YEARS = ["1999", "2000", "2002", "2004", "2006", "2008", "2009"]


def points(values):
    return [{"label": year, "value": value} for year, value in zip(YEARS, values) if value is not None]


def test_39_a_line_with_one_point_is_described():
    raw = answer("line", [{"name": "Ireland", "points": points([6.9, 8.0, 9.8, 11.9, 12.1, 12.5, 12.8])},
                          {"name": "Bulgaria", "points": points([4.8, 4.5, 4.2, 3.8, 4.3, 4.7, 5.0])},
                          {"name": "Romania", "points": [{"label": "2009", "value": 2.2}]}], unit="%")
    text = sentence(raw)
    assert "There are 3 lines and 7 points." in text
    assert "Ireland starts at 6.9 percent in 1999 and ends at 12.8 percent in 2009." in text
    assert "Romania has one point: 2.2 percent in 2009." in text


def test_a_line_that_starts_late_is_described_over_its_own_points():
    raw = answer("line", [{"name": "A", "points": points([1, 2, 3, 4, 5, 6, 7])},
                          {"name": "B", "points": points([None, None, 9, 8, 7, None, None])}])
    assert "B starts at 9 in 2002 and ends at 7 in 2006. Its highest point is 9 in 2002." in sentence(raw)


def test_a_full_line_chart_is_unchanged():
    data = {"type": "line", "title": "T", "x_label": "Year", "y_label": "Share", "categories": ["2019", "2020"],
            "series": [{"name": "Rate", "values": [6.1, 5.4]}]}
    assert describe(data) == ("Line chart titled T. The horizontal axis is Year. The vertical axis is Share. "
                              "There is 1 line and 2 points. Rate starts at 6.1 in 2019 and ends at 5.4 in 2020. "
                              "Its highest point is 6.1 in 2019. Its lowest point is 5.4 in 2020.")


def test_a_bar_chart_with_a_gap_is_still_refused():
    raw = answer("bar", [{"name": "A", "points": points([1, 2, 3, 4, 5, 6, 7])},
                         {"name": "B", "points": points([None, 2, 3, 4, 5, 6, 7])}])
    with pytest.raises(ValueError):
        sentence(raw)


def test_a_line_with_no_points_is_refused():
    data = {"type": "line", "title": "T", "categories": ["a", "b"],
            "series": [{"name": "A", "values": [1, 2]}, {"name": "B", "values": [None, None]}]}
    with pytest.raises(ValueError):
        describe(data)


def test_gaps_in_every_line_are_refused():
    # no line covers every category (as when a model uses the values as labels): the categories cannot be trusted
    raw = answer("line", [{"name": "Approve", "points": [{"label": "54", "value": 54}, {"label": "57", "value": 57}]},
                          {"name": "Disapprove", "points": [{"label": "31", "value": 31}, {"label": "33", "value": 33}]}])
    with pytest.raises(ValueError):
        sentence(raw)


def test_an_unreadable_value_in_a_line_is_still_refused():
    raw = answer("line", [{"name": "A", "points": points([1, 2, 3, 4, 5, 6, "about 7"])}])
    with pytest.raises(ValueError):
        sentence(raw)


def test_the_estimate_sentence_still_ends_a_line_with_gaps():
    data = {"type": "line", "title": "", "categories": ["a", "b"], "verified": None,
            "series": [{"name": "A", "values": [1, 2]}, {"name": "B", "values": [None, 3]}]}
    assert describe(data).endswith("B has one point: 3 in b. " + ESTIMATE_SENTENCE)


def test_an_axis_title_ending_in_a_full_stop_gets_one_full_stop():
    data = {"type": "bar", "title": "", "x_label": "", "y_label": "Share of adults.", "categories": ["a"], "values": [1]}
    assert "The vertical axis is Share of adults. There" in describe(data)


REGIONS = {"type": "pie", "labels": ["West", "Midwest", "South"], "values": [69, 65, 68]}   # each its own share


def test_pie_values_printed_with_a_percent_sign_are_said_as_printed():
    text = describe(dict(REGIONS, printed_percent=True))
    assert "West is 69%, Midwest is 65%, South is 68%" in text


def test_pie_values_with_no_percent_sign_are_still_turned_into_shares():
    assert "West is 34.2%" in describe(REGIONS)                     # 69 of 202


def test_the_check_knows_when_every_value_was_printed_with_a_percent_sign(monkeypatch):
    from pdfaccess import chart_check
    printed = [(69, "%", (0, 0, 9, 9)), (65, "%", (20, 0, 9, 9)), (68, "%", (40, 0, 9, 9))]
    monkeypatch.setattr(chart_check, "read_printed_numbers", lambda png: printed)
    assert chart_check.verify_chart(b"", REGIONS)["printed_percent"] is True
    monkeypatch.setattr(chart_check, "read_printed_numbers", lambda png: [(n, None, b) for n, _u, b in printed])
    assert chart_check.verify_chart(b"", REGIONS)["printed_percent"] is False
