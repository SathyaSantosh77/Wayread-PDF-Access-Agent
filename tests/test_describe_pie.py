import pytest

from pdfaccess.describe import describe_pie

SHARE = {"type": "pie", "title": "Where the budget goes", "labels": ["Rent", "Food", "Travel"], "values": [50, 30, 20]}


def test_pie_and_donut_are_named_correctly():
    assert "pie chart" in describe_pie(SHARE).lower()
    assert "donut chart" in describe_pie(dict(SHARE, type="donut")).lower()
    assert "Where the budget goes" in describe_pie(SHARE)


def test_every_slice_has_its_percentage():
    text = describe_pie(SHARE)
    for label, percent in (("Rent", "50%"), ("Food", "30%"), ("Travel", "20%")):
        assert label in text and percent in text


def test_raw_counts_are_turned_into_percentages():
    text = describe_pie(dict(SHARE, values=[5, 3, 2]))
    assert "50%" in text and "30%" in text and "20%" in text


def test_names_largest_and_smallest_slice():
    text = describe_pie(SHARE).lower()
    assert "largest" in text and "rent" in text
    assert "smallest" in text and "travel" in text


def test_tie_for_largest_names_every_tied_slice():
    text = describe_pie(dict(SHARE, values=[40, 40, 20]))
    assert "Rent" in text and "Food" in text
    assert "largest" in text.lower()


def test_never_says_majority():
    assert "majority" not in describe_pie(dict(SHARE, values=[60, 30, 10])).lower()


def test_one_decimal_only_when_needed():
    text = describe_pie(dict(SHARE, values=[1, 1, 1]))
    assert "33.3%" in text


@pytest.mark.parametrize("change", [
    {"labels": [], "values": []},
    {"labels": ["a", "b"], "values": [1]},
    {"labels": ["a", "b"], "values": [1, "x"]},
    {"labels": ["a", "b"], "values": [1, -1]},
    {"labels": ["a", "b"], "values": [0, 0]},
])
def test_unusable_data_raises_value_error(change):
    with pytest.raises(ValueError):
        describe_pie(dict(SHARE, **change))
