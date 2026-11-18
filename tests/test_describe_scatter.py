import pytest

from pdfaccess.describe import describe_scatter

DOTS = {"type": "scatter", "title": "Height and weight", "x_label": "Height (cm)", "y_label": "Weight (kg)",
        "points": [[150, 50], [160, 58], [170, 66], [180, 80]]}


def test_says_kind_title_and_axes():
    text = describe_scatter(DOTS)
    assert "scatter plot" in text.lower()
    assert "Height and weight" in text
    assert "Height (cm)" in text and "Weight (kg)" in text


def test_counts_points():
    assert "4 points" in describe_scatter(DOTS)
    assert "1 point" in describe_scatter(dict(DOTS, points=[[1, 2]]))
    assert "1 points" not in describe_scatter(dict(DOTS, points=[[1, 2]]))


def test_gives_the_range_of_each_axis():
    text = describe_scatter(DOTS)
    assert "150" in text and "180" in text      # x range
    assert "50" in text and "80" in text        # y range


def test_lists_every_point_when_there_are_few():
    text = describe_scatter(DOTS)
    for x, y in DOTS["points"]:
        assert f"({x}, {y})" in text


def test_does_not_list_points_when_there_are_many():
    many = dict(DOTS, points=[[i, i * 2] for i in range(40)])
    text = describe_scatter(many)
    assert "40 points" in text
    assert "(3, 6)" not in text


def test_never_claims_a_relationship():
    text = describe_scatter(DOTS).lower()
    for word in ("correlation", "trend", "positive", "negative", "relationship", "increase"):
        assert word not in text


@pytest.mark.parametrize("points", [
    [],
    [[1]],
    [[1, 2, 3]],
    [[1, "x"]],
    "not a list",
])
def test_unusable_data_raises_value_error(points):
    with pytest.raises(ValueError):
        describe_scatter(dict(DOTS, points=points))
