import pikepdf
import pytest

from pdfaccess.nodes.placeholders import placeholder_figures, set_figure_description
from test_placeholder_figures import PLACEHOLDER, make_pdf

TWO_FIGURES = [("Figure", 1, PLACEHOLDER.format(1)), ("Figure", 2, PLACEHOLDER.format(2))]


def alt_of(path, objgen):
    with pikepdf.open(path) as pdf:
        return str(pdf.get_object(objgen).Alt)


def test_the_description_is_written_into_the_figure(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", TWO_FIGURES)
    first = placeholder_figures(path)[0]
    set_figure_description(path, first["objgen"], "A bar chart with 3 bars.")
    assert alt_of(path, first["objgen"]) == "A bar chart with 3 bars."


def test_the_other_figures_are_not_touched(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", TWO_FIGURES)
    first, second = placeholder_figures(path)
    set_figure_description(path, first["objgen"], "A bar chart with 3 bars.")
    assert alt_of(path, second["objgen"]) == PLACEHOLDER.format(2)


def test_a_described_figure_is_no_longer_listed_as_waiting(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", TWO_FIGURES)
    first = placeholder_figures(path)[0]
    set_figure_description(path, first["objgen"], "A bar chart with 3 bars.")
    assert [item["page"] for item in placeholder_figures(path)] == [2]


def test_spaces_around_the_text_are_trimmed(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", TWO_FIGURES)
    first = placeholder_figures(path)[0]
    set_figure_description(path, first["objgen"], "  A pie chart.  \n")
    assert alt_of(path, first["objgen"]) == "A pie chart."


def test_an_empty_description_is_refused_and_the_placeholder_stays(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", TWO_FIGURES)
    first = placeholder_figures(path)[0]
    with pytest.raises(ValueError):
        set_figure_description(path, first["objgen"], "   ")
    assert alt_of(path, first["objgen"]) == PLACEHOLDER.format(1)


def test_an_object_that_is_not_a_figure_is_refused(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [("P", 1, "a paragraph"), ("Figure", 1, PLACEHOLDER.format(1))])
    with pikepdf.open(path) as pdf:
        paragraph = pdf.Root.StructTreeRoot.K[0].K[0].objgen          # the P element
    with pytest.raises(ValueError):
        set_figure_description(path, paragraph, "A bar chart.")
