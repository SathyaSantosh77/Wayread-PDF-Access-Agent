import pytest

from pdfaccess.describe import describe, describe_table

HANDOUT = {
    "type": "table", "title": "7.013 Section Problem Replication and Central Dogma",
    "columns": ["Process", "Done by", "Start Signal", "Stop signal"],
    "rows": [["DNA Replication", "", "", ""], ["RNA Transcription", "", "", ""], ["Protein Translation", "", "", ""]],
}


def test_an_empty_worksheet_table_is_described_without_inventing_content():
    text = describe_table(HANDOUT)
    assert text.startswith("Table titled 7.013 Section Problem Replication and Central Dogma.")
    assert "It has 4 columns and 3 rows below the column names." in text
    assert "The columns are: Process, Done by, Start Signal, Stop signal." in text
    assert "Row 1: Process is DNA Replication." in text and "Row 3: Process is Protein Translation." in text
    assert text.count("empty") == 1 and text.endswith("Cells that are not mentioned are empty.")


def test_filled_cells_are_read_and_numbers_lose_a_useless_decimal():
    data = {"type": "table", "columns": ["Faculty", "Students"], "rows": [["Science", 1200.0], ["Arts", "900"]]}
    text = describe(data)
    assert text.startswith("Table.")
    assert "Row 1: Faculty is Science, Students is 1200." in text and "Row 2: Faculty is Arts, Students is 900." in text


def test_a_row_with_nothing_in_it_is_not_read_out():
    data = {"type": "table", "columns": ["A", "B"], "rows": [["", ""], ["x", "y"]]}
    text = describe_table(data)
    assert "Row 1" not in text and "Row 2: A is x, B is y." in text


def test_a_big_table_gives_the_shape_not_every_cell():
    data = {"type": "table", "columns": ["A", "B"], "rows": [["x", "y"]] * 20}
    text = describe_table(data)
    assert "too large to list" in text and "Row 1:" not in text


@pytest.mark.parametrize("bad", [
    {"columns": [], "rows": [["a"]]},
    {"columns": ["A"], "rows": []},
    {"columns": ["A", "B"], "rows": [["only one"]]},          # a cell is missing: we will not guess where
    {"columns": ["A"], "rows": ["not a list"]},
    {"columns": ["", ""], "rows": [["a", "b"]]},
    {"columns": ["A"], "rows": [[{"nested": 1}]]},
])
def test_data_we_cannot_describe_honestly_is_refused(bad):
    with pytest.raises(ValueError):
        describe_table(bad)


def test_a_fully_filled_table_says_nothing_about_empty_cells():
    data = {"type": "table", "columns": ["A", "B"], "rows": [["x", "y"], ["z", "w"]]}
    assert "empty" not in describe_table(data)


def test_nothing_extra_is_added_about_where_the_table_came_from():
    text = describe_table(HANDOUT)
    assert "picture" not in text and "Warning" not in text and "wrong" not in text


def test_arrows_written_in_brackets_by_the_model_are_read_as_they_are():
    data = {"type": "table", "columns": ["Process", "Done by"],
            "rows": [["[arrow pointing down] Transcription RNA", "cell"]]}
    assert "Process is [arrow pointing down] Transcription RNA" in describe_table(data)


def test_a_title_that_is_already_text_on_the_page_is_not_repeated():
    page = "Some text.\n7.013 Section Problem: Replication and Central Dogma\nMore text."
    text = describe(HANDOUT, page_text=page)
    assert text.startswith("Table.") and "Central Dogma" not in text
    assert describe(HANDOUT, page_text="unrelated words").startswith("Table titled 7.013 Section Problem")
    assert describe(HANDOUT).startswith("Table titled")


def test_a_chart_title_is_also_left_out_when_it_is_on_the_page():
    bar = {"type": "bar", "title": "Enrolment by faculty", "x_label": "Faculty", "y_label": "Students",
           "categories": ["Science", "Arts"], "values": [1200, 900]}
    assert describe(bar, page_text="Figure 1. Enrolment by Faculty").startswith("Bar chart.")
    assert describe(bar, page_text="").startswith("Bar chart titled Enrolment by faculty.")


def test_arrows_are_written_as_points_to():
    data = {"type": "table", "columns": ["Process", "Done by"],
            "rows": [["Replication", "DNA"], ["Transcription", "RNA"]],
            "arrows": [{"from": "Replication", "to": "DNA"}, {"from": "replication", "to": "dna"}]}
    text = describe_table(data)
    assert "Replication points to DNA." in text
    assert text.count("points to") == 1                     # the repeated arrow is said once


def test_an_arrow_whose_ends_are_not_in_the_table_is_dropped():
    data = {"type": "table", "columns": ["A", "B"], "rows": [["x", "y"]],
            "arrows": [{"from": "x", "to": "invented"}, {"from": "x", "to": "x"}, "junk",
                       {"from": {"a": 1}, "to": "y"}, {"from": "x", "to": "y"}]}
    text = describe_table(data)
    assert "invented" not in text
    assert text.count("points to") == 1 and "x points to y." in text


def test_no_arrows_means_no_arrow_sentence():
    data = {"type": "table", "columns": ["A"], "rows": [["x"]], "arrows": "nonsense"}
    assert "points to" not in describe_table(data)
