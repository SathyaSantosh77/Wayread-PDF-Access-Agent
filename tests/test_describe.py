import pytest

from pdfaccess.describe import describe_bar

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
