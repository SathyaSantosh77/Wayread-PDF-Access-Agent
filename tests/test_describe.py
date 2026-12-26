import pytest

from pdfaccess.describe import describe, describe_bar, short_description

SALES = {"type": "bar", "title": "Quarterly sales", "x_label": "Quarter", "y_label": "Sales (thousands)",
         "categories": ["Q1", "Q2", "Q3", "Q4"], "values": [12, 18, 9, 20]}


def test_says_what_kind_of_chart_and_its_title():
    text = describe_bar(SALES)
    assert "bar chart" in text.lower()
    assert "Quarterly sales" in text


def test_names_both_axes():
    text = describe_bar(SALES)
    assert "Quarter" in text
    assert "Sales (thousands)" in text


def test_gives_every_category_with_its_value():
    text = describe_bar(SALES)
    for name, value in zip(SALES["categories"], SALES["values"]):
        assert f"{name}" in text and f"{value}" in text


def test_reports_highest_and_lowest():
    text = describe_bar(SALES)
    assert "highest" in text.lower() and "Q4" in text
    assert "lowest" in text.lower() and "Q3" in text


def test_never_invents_a_trend():
    text = describe_bar(SALES).lower()
    for word in ("trend", "increase", "decrease", "grow", "decline", "majority"):
        assert word not in text


def test_whole_numbers_have_no_decimal_point():
    assert "12.0" not in describe_bar(SALES)


def test_tie_for_highest_names_every_tied_bar():
    data = dict(SALES, values=[20, 5, 20, 7])
    text = describe_bar(data)
    assert "Q1" in text and "Q3" in text


def test_single_bar_does_not_claim_highest_and_lowest():
    data = dict(SALES, categories=["Q1"], values=[12])
    text = describe_bar(data).lower()
    assert "highest" not in text and "lowest" not in text


@pytest.mark.parametrize("bad", [
    {"categories": [], "values": []},
    {"categories": ["a", "b"], "values": [1]},
    {"categories": ["a"], "values": ["x"]},
])
def test_unusable_data_raises_value_error(bad):
    with pytest.raises(ValueError):
        describe_bar(dict(SALES, **bad))


def test_the_models_own_words_drop_numbers_stop_at_40_words_and_say_they_are_not_checked():
    from pdfaccess.describe import ai_description
    assert ai_description("Sales grew fast. They hit 40% in 2020. Then fell") == "AI description. Sales grew fast. Then fell."
    assert ai_description("In 2020: 5.") is None and ai_description("") is None
    assert ai_description("Support for the U.S. campaign rose 40 points. Most approve.") == "AI description. Most approve."
    assert len(ai_description("word " * 60).split()) == 2 + 40


def test_the_models_own_words_keep_a_number_only_when_it_is_printed_on_the_chart():
    from pdfaccess.describe import ai_description
    text = "Unemployment ranged from a low of 2.7% to a high of 9.2%. It rose by 40 in 2015."
    assert ai_description(text, printed=[2.6, 9.2]) == \
        "AI description. Unemployment ranged from a low of around 2.7% to a high of 9.2%."
    assert ai_description("It rose from 2000 to 2020.", printed=[2021]) == "AI description. It rose from 2000 to 2020."


def test_a_money_unit_keeps_its_size_from_the_axis_title():
    from pdfaccess.describe import describe
    data = {"type": "bar", "title": "", "x_label": "", "y_label": "Expenditure in billion GBP", "unit": "\u00a3",
            "categories": ["1996", "2019"], "values": [5.7, 12.1]}
    assert "1996 is 5.7 billion pounds" in describe(data)
    assert "5.7 percent" in describe(dict(data, unit="%", y_label="Share in billion"))


def test_a_line_that_skips_every_other_quarter_says_points_may_be_missing():
    from pdfaccess.describe import SKIPPED_SENTENCE, describe
    line = {"type": "line", "title": "", "x_label": "", "y_label": "", "series": [{"name": "Change", "values": [1, 2, 3, 4]}]}
    assert SKIPPED_SENTENCE in describe(dict(line, categories=["2010 Q1", "2010 Q3", "2011 Q1", "2011 Q3"]))
    assert SKIPPED_SENTENCE not in describe(dict(line, categories=["2010 Q1", "2010 Q2", "2010 Q3", "2010 Q4"]))
    assert SKIPPED_SENTENCE not in describe(dict(line, categories=["2000", "2002", "2004", "2006"]))


def test_a_long_description_stops_at_its_last_full_sentence_within_40_words():
    from pdfaccess.describe import ai_description
    first = "Sales " + "rose " * 20 + "fast."
    assert ai_description(first + " Then " + "they fell " * 15 + "slowly.") == "AI description. " + first


WEEKS = {"type": "bar", "title": "Sales growth", "y_label": "Growth", "unit": "%",
         "categories": ["Beverage", "Alcohol", "Dairy"],
         "series": [{"name": "Week ending March 8", "values": [9.5, 3.5, 6.5]},
                    {"name": "Week ending April 12", "values": [6.5, 29.5, 22.5]},
                    {"name": "Week ending May 3", "values": [1.5, 24.5, 18.5]}]}


def test_grouped_bars_with_many_values_get_a_short_sentence():
    text = short_description(WEEKS)
    assert text.startswith("Bar chart titled Sales growth. There are 3 groups and 3 series. "
                           "The groups are Beverage, Alcohol and Dairy. "
                           "The series are Week ending March 8, April 12 and May 3.")
    assert "Week ending April 12: highest is Alcohol at 29.5 percent, lowest is Beverage at 6.5 percent." in text
    assert "Dairy: " not in text and "table" not in text              # the shape of the chart, not every value


def test_few_values_or_one_series_keep_the_full_sentence():
    small = dict(WEEKS, series=WEEKS["series"][:2])                    # 6 values
    assert short_description(small) is None
    assert short_description(SALES) is None


def test_many_single_bars_say_the_count_and_the_three_highest_and_lowest():
    bars = {"type": "bar", "categories": list("ABCDEFGHI"), "values": [5, 9, 1, 7, 3, 8, 2, 6, 4]}
    text = short_description(bars)
    assert "There are 9 bars. The 3 highest are B at 9, F at 8 and D at 7. The 3 lowest are C at 1, G at 2 and E at 3." in text


def test_other_charts_keep_their_full_sentence():
    pie = {"type": "pie", "labels": list("ABCDEFGHI"), "values": [20, 15, 15, 10, 10, 10, 10, 5, 5]}
    line = {"type": "line", "categories": [str(y) for y in range(2010, 2020)], "series": [{"name": "Men", "values": list(range(10))}]}
    assert short_description(pie) is None and short_description(line) is None


def test_the_money_named_in_the_axis_title_beats_the_models_sign():
    chart = dict(SALES, y_label="Market size in billion U.S. dollars", unit="€")
    text = describe(chart)
    assert "billion dollars" in text and "euros" not in text


def test_an_axis_in_kg_is_not_money_whatever_sign_the_model_gave():
    chart = dict(SALES, x_label="kg", y_label="", unit="€", values=[214.9, 210, 191.7, 96.6])
    text = describe(chart)
    assert "214.9" in text and "euros" not in text
