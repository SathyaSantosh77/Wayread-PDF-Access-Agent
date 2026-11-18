import pytest

from pdfaccess.describe import describe

BAR = {"type": "bar", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["a", "b"], "values": [1, 2]}
LINE = {"type": "line", "title": "T", "x_label": "X", "y_label": "Y", "categories": ["a", "b"],
        "series": [{"name": "S", "values": [1, 2]}]}
PIE = {"type": "pie", "title": "T", "labels": ["a", "b"], "values": [1, 2]}
DONUT = dict(PIE, type="donut")
SCATTER = {"type": "scatter", "title": "T", "x_label": "X", "y_label": "Y", "points": [[1, 2]]}


@pytest.mark.parametrize("data, word", [(BAR, "bar chart"), (LINE, "line chart"), (PIE, "pie chart"),
                                        (DONUT, "donut chart"), (SCATTER, "scatter plot")])
def test_picks_the_right_writer(data, word):
    assert word in describe(data).lower()


def test_type_is_not_case_sensitive():
    assert "bar chart" in describe(dict(BAR, type="Bar")).lower()


@pytest.mark.parametrize("data", [{"type": "sankey"}, {"title": "no type"}, {}])
def test_unknown_or_missing_type_raises_value_error(data):
    with pytest.raises(ValueError):
        describe(data)
