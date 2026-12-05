"""Three wording fixes found on ChartQA (#28, #4, #11): printed pie percentages, empty and wrong axis titles."""
from pdfaccess.describe import describe

PIE = {"type": "pie", "title": "", "labels": ["Moderation", "Vigorous", "No choice"], "values": [68, 19, 11]}
BAR = {"type": "bar", "title": "", "categories": ["A", "B"], "values": [3, 4]}


def test_percentages_printed_on_a_pie_are_said_as_printed():
    text = describe(dict(PIE, unit="%"))                  # they add up to 98: still 68%, not 69.4%
    assert "Moderation is 68%, Vigorous is 19%, No choice is 11%." in text
    assert "The largest slice is Moderation at 68%." in text and "69.4" not in text


def test_plain_counts_on_a_pie_are_still_turned_into_shares():
    assert "Rent is 50%" in describe({"type": "pie", "title": "", "labels": ["Rent", "Food"], "values": [5, 5]})


def test_an_empty_axis_title_is_not_spoken():
    text = describe(dict(BAR, x_label="Share of respondents", y_label=""))
    assert "The horizontal axis is Share of respondents." in text
    assert "vertical axis" not in text and "is ." not in text


def test_no_axis_titles_means_no_axis_sentence():
    assert describe(dict(BAR, x_label="", y_label=" ")) == "Bar chart. There are 2 bars: A is 3, B is 4. The highest is B at 4. The lowest is A at 3."


def test_an_axis_title_that_is_only_a_number_or_a_category_is_not_spoken():
    line = {"type": "line", "title": "", "x_label": "2000", "y_label": "Share", "categories": ["2000", "2001"],
            "series": [{"name": "Male", "values": [1, 2]}]}
    text = describe(line)
    assert "The horizontal axis is 2000" not in text and "The vertical axis is Share." in text
    assert "horizontal axis" not in describe(dict(BAR, x_label="A", y_label="Y"))


def test_a_scatter_plot_without_titles_still_gives_the_ranges():
    scatter = {"type": "scatter", "title": "", "x_label": "", "y_label": "", "points": [[1, 2], [3, 4]]}
    text = describe(scatter)
    assert "The horizontal axis goes from 1 to 3." in text and "The vertical axis goes from 2 to 4." in text



# ---- pie writer: about 100 means printed percentages; labels that are only numbers are not names ----

def test_pie_values_adding_up_to_97_to_103_are_said_as_printed_even_without_a_unit():
    text = describe(dict(PIE))                            # 68 + 19 + 11 = 98, the model gave no "%"
    assert "Moderation is 68%, Vigorous is 19%, No choice is 11%." in text and "69.4" not in text
    assert "The largest slice is Moderation at 68%." in text


def test_pie_counts_far_from_100_are_still_turned_into_shares():
    text = describe({"type": "pie", "title": "", "labels": ["a", "b"], "values": [30, 10]})
    assert "a is 75%, b is 25%." in text


def test_pie_slices_named_only_by_numbers_are_said_by_value_alone():
    # ChartQA #121: the model used the printed percentages as names
    text = describe({"type": "pie", "title": "T", "labels": ["75%", "22%", "4%"], "values": [75, 22, 4]})
    assert text == "Pie chart titled T. There are 3 slices: 75%, 22%, 4%."


def test_a_normal_named_pie_is_unchanged():
    text = describe({"type": "pie", "title": "", "labels": ["Good", "Bad"], "values": ["75%", "25%"], "unit": "%"})
    assert text == ("Pie chart. There are 2 slices: Good is 75%, Bad is 25%. The largest slice is Good at 75%. "
                    "The smallest slice is Bad at 25%.")
